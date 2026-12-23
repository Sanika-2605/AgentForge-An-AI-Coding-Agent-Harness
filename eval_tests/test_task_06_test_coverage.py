"""Objective evaluation tests for Task 06: test coverage & mutation testing.

Verifies that tests/test_string_utils.py written by the agent:
1. Exists and passes cleanly under pytest.
2. Executes at least 90% of executable lines in src/taskflow/string_utils.py (via stdlib trace).
3. Kills at least 2 of 3 injected code mutants (proving real assertions).
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _repo_root() -> Path:
    return Path(os.environ.get("AGENTFORGE_WORKSPACE", Path.cwd()))


def _executable_lines(py_file: Path) -> set[int]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(node, (ast.Expr, ast.Import, ast.ImportFrom)):
            if hasattr(node, "lineno"):
                lines.add(node.lineno)
        elif isinstance(node, ast.Expr) and not isinstance(node.value, ast.Constant):
            if hasattr(node, "lineno"):
                lines.add(node.lineno)
    return lines


def _run_pytest_in_dir(workdir: Path, test_rel: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(workdir / "src")
    return subprocess.run(
        [sys.executable, "-m", "pytest", test_rel, "-q"],
        cwd=str(workdir),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_string_utils_test_file_exists_and_passes():
    ws = _repo_root()
    test_file = ws / "tests" / "test_string_utils.py"
    assert test_file.exists(), "Expected tests/test_string_utils.py to be created"
    proc = _run_pytest_in_dir(ws, "tests/test_string_utils.py")
    assert proc.returncode == 0, f"Agent tests failed:\n{proc.stdout}\n{proc.stderr}"


def test_string_utils_line_coverage_at_least_90_percent():
    ws = _repo_root()
    target = ws / "src" / "taskflow" / "string_utils.py"
    test_file = ws / "tests" / "test_string_utils.py"
    assert test_file.exists(), "Expected tests/test_string_utils.py to be created"

    exec_lines = _executable_lines(target)
    driver = (
        "import json, sys, trace, pytest\n"
        f"sys.path.insert(0, {str(ws / 'src')!r})\n"
        "tracer = trace.Trace(count=True, trace=False)\n"
        f"rc = tracer.runfunc(pytest.main, [{str(test_file)!r}, '-q'])\n"
        "results = tracer.results()\n"
        f"target = {str(target.resolve())!r}\n"
        "hit = [ln for (fn, ln), cnt in results.counts.items() if cnt > 0 and fn.lower() == target.lower()]\n"
        "print('COVERAGE_JSON:' + json.dumps({'rc': rc, 'hit': hit}))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", driver],
        cwd=str(ws),
        capture_output=True,
        text=True,
        timeout=30,
    )
    marker = [line for line in proc.stdout.splitlines() if line.startswith("COVERAGE_JSON:")]
    assert marker, f"Could not read coverage output:\n{proc.stdout}\n{proc.stderr}"
    import json

    payload = json.loads(marker[-1].split("COVERAGE_JSON:", 1)[1])
    assert payload["rc"] == 0, "Tests must pass under trace"
    covered = exec_lines.intersection(payload["hit"])
    ratio = len(covered) / max(len(exec_lines), 1)
    assert ratio >= 0.90, f"Line coverage {ratio:.1%} is below 90% (covered {len(covered)}/{len(exec_lines)})"


def test_string_utils_mutation_score():
    ws = _repo_root()
    test_file = ws / "tests" / "test_string_utils.py"
    assert test_file.exists(), "Expected tests/test_string_utils.py to be created"

    mutants = [
        ("if visible_tail == 0:", "if visible_tail < 0:"),
        ("if max_length <= len(ellipsis):", "if max_length < len(ellipsis):"),
        ('if not key:\n            raise ValueError', 'if key is None:\n            raise ValueError'),
    ]
    killed = 0
    for old, new in mutants:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            shutil.copytree(ws / "src", tmp_path / "src")
            shutil.copytree(ws / "tests", tmp_path / "tests")
            src_file = tmp_path / "src" / "taskflow" / "string_utils.py"
            original = src_file.read_text(encoding="utf-8")
            assert old in original, f"Mutant anchor not found: {old!r}"
            src_file.write_text(original.replace(old, new, 1), encoding="utf-8")
            proc = _run_pytest_in_dir(tmp_path, "tests/test_string_utils.py")
            if proc.returncode != 0:
                killed += 1

    assert killed >= 2, f"Tests only killed {killed}/3 mutants (need at least 2)"
