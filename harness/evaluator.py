"""Objective pytest evaluation and failure diagnostic parsing."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from harness.permissions import redact_secrets

_COUNT_PATTERNS: dict[str, re.Pattern[str]] = {
    "passed": re.compile(r"(\d+)\s+passed"),
    "failed": re.compile(r"(\d+)\s+failed"),
    "errors": re.compile(r"(\d+)\s+errors?"),
    "skipped": re.compile(r"(\d+)\s+skipped"),
}
_FAILED_NODE_PATTERN = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)", re.MULTILINE)


@dataclass
class EvaluationResult:
    """Structured result of evaluating a workspace with pytest."""

    passed: bool
    exit_code: int
    passed_count: int = 0
    failed_count: int = 0
    error_count: int = 0
    skipped_count: int = 0
    duration_seconds: float = 0.0
    failed_tests: list[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    error_message: str | None = None

    @property
    def total_executed(self) -> int:
        return self.passed_count + self.failed_count + self.error_count

    @property
    def pass_rate(self) -> float:
        total = self.total_executed
        if total == 0:
            return 0.0
        return self.passed_count / total

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["total_executed"] = self.total_executed
        payload["pass_rate"] = round(self.pass_rate, 4)
        return payload


def parse_pytest_counts(output: str) -> dict[str, int]:
    """Parse passed/failed/error/skipped counts from pytest output."""
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    summary_line = ""
    for line in reversed(output.splitlines()):
        stripped = line.strip()
        if any(k in stripped for k in ("passed", "failed", "error", "skipped")):
            summary_line = stripped
            break
    target = summary_line or output
    for key, pattern in _COUNT_PATTERNS.items():
        match = pattern.search(target)
        if match:
            counts[key] = int(match.group(1))
    return counts


def parse_failed_tests(output: str) -> list[str]:
    """Extract failing or erroring pytest node IDs from output."""
    seen: list[str] = []
    for match in _FAILED_NODE_PATTERN.finditer(output):
        node = match.group(1).strip()
        if node not in seen:
            seen.append(node)
    return seen


def evaluate_workspace(
    workspace: Path,
    eval_test_path: Path,
    timeout_seconds: int = 60,
    extra_args: list[str] | None = None,
) -> EvaluationResult:
    """Run pytest objectively against a workspace copy.

    Sets `AGENTFORGE_WORKSPACE` and `PYTHONPATH=<workspace>/src` so tests stored
    outside the agent-editable workspace grade the candidate implementation safely.
    """
    if not workspace.exists():
        return EvaluationResult(
            passed=False,
            exit_code=-1,
            error_message=f"Workspace directory not found: {workspace}",
        )
    if not eval_test_path.exists():
        return EvaluationResult(
            passed=False,
            exit_code=-1,
            error_message=f"Evaluation test path not found: {eval_test_path}",
        )

    test_resolved = eval_test_path.resolve()
    root_dir = test_resolved.parent if test_resolved.is_file() else test_resolved
    cache_dir = workspace.resolve() / ".pytest_cache"

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        str(test_resolved),
        "--rootdir",
        str(root_dir),
        "--confcutdir",
        str(root_dir),
        "-o",
        f"cache_dir={cache_dir}",
        "--tb=short",
        "-v",
        "--no-header",
    ]
    if extra_args:
        cmd.extend(extra_args)

    env = os.environ.copy()
    src_dir = workspace / "src"
    python_paths = [str(src_dir.resolve())] if src_dir.exists() else [str(workspace.resolve())]
    if env.get("PYTHONPATH"):
        python_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_paths)
    env["AGENTFORGE_WORKSPACE"] = str(workspace.resolve())

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workspace.resolve()),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - start
        raw_out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        raw_err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return EvaluationResult(
            passed=False,
            exit_code=-1,
            duration_seconds=round(elapsed, 3),
            stdout=redact_secrets(raw_out),
            stderr=redact_secrets(raw_err),
            timed_out=True,
            error_message=f"pytest timed out after {timeout_seconds}s",
        )
    except OSError as exc:
        elapsed = time.perf_counter() - start
        return EvaluationResult(
            passed=False,
            exit_code=-1,
            duration_seconds=round(elapsed, 3),
            error_message=f"Failed to execute pytest: {exc}",
        )

    elapsed = time.perf_counter() - start
    combined = f"{proc.stdout}\n{proc.stderr}"
    counts = parse_pytest_counts(combined)
    failed_nodes = parse_failed_tests(combined)
    total_exec = counts["passed"] + counts["failed"] + counts["errors"]

    # Strict pass criterion: exit code 0, zero failures/errors, and at least one executed test.
    passed = (
        proc.returncode == 0
        and counts["failed"] == 0
        and counts["errors"] == 0
        and total_exec > 0
    )

    return EvaluationResult(
        passed=passed,
        exit_code=proc.returncode,
        passed_count=counts["passed"],
        failed_count=counts["failed"],
        error_count=counts["errors"],
        skipped_count=counts["skipped"],
        duration_seconds=round(elapsed, 3),
        failed_tests=failed_nodes,
        stdout=redact_secrets(proc.stdout),
        stderr=redact_secrets(proc.stderr),
    )


def format_failure_diagnostics(result: EvaluationResult, max_chars: int = 4000) -> str:
    """Format concise, actionable pytest failure diagnostics for the Code Agent."""
    if result.passed:
        return "All tests passed."

    lines = [
        "Automated pytest verification FAILED.",
        f"- Exit code: {result.exit_code}",
        f"- Summary: {result.passed_count} passed, {result.failed_count} failed, "
        f"{result.error_count} errors, {result.skipped_count} skipped",
    ]
    if result.error_message:
        lines.append(f"- Error: {result.error_message}")
    if result.failed_tests:
        lines.append("- Failed test IDs:")
        for node in result.failed_tests[:20]:
            lines.append(f"  - {node}")

    detail = (result.stdout or "").strip()
    if result.stderr and result.stderr.strip():
        detail = f"{detail}\n--- stderr ---\n{result.stderr.strip()}" if detail else result.stderr.strip()

    if len(detail) > max_chars:
        detail = detail[-max_chars:]
        detail = "[...truncated earlier output...]\n" + detail

    lines.append("")
    lines.append("Pytest traceback/output:")
    lines.append("```text")
    lines.append(detail)
    lines.append("```")
    lines.append("")
    lines.append(
        "Fix the root cause in the target source file(s) only. "
        "Do not weaken or bypass requirements. Re-check all edge cases."
    )
    return "\n".join(lines)
