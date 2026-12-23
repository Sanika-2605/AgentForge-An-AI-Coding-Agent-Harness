"""Unit tests for harness.evaluator."""

from pathlib import Path

from harness.evaluator import (
    EvaluationResult,
    evaluate_workspace,
    format_failure_diagnostics,
    parse_failed_tests,
    parse_pytest_counts,
)


def test_parse_pytest_counts():
    sample = """
tests/test_a.py::test_one PASSED
tests/test_a.py::test_two FAILED
FAILED tests/test_a.py::test_two - AssertionError
1 failed, 3 passed, 1 skipped in 0.12s
"""
    counts = parse_pytest_counts(sample)
    assert counts == {"passed": 3, "failed": 1, "errors": 0, "skipped": 1}
    assert parse_failed_tests(sample) == ["tests/test_a.py::test_two"]


def test_evaluate_workspace_passing_and_failing(tmp_path: Path):
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True)
    (ws / "src" / "calc.py").write_text("def add(a, b): return a + b\n", encoding="utf-8")

    test_file = tmp_path / "test_calc.py"
    test_file.write_text(
        "from calc import add\n"
        "def test_ok(): assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    res_pass = evaluate_workspace(ws, test_file)
    assert res_pass.passed is True
    assert res_pass.passed_count == 1
    assert res_pass.pass_rate == 1.0

    # Break implementation
    (ws / "src" / "calc.py").write_text("def add(a, b): return a - b\n", encoding="utf-8")
    res_fail = evaluate_workspace(ws, test_file)
    assert res_fail.passed is False
    assert res_fail.failed_count == 1
    assert len(res_fail.failed_tests) == 1
    diag = format_failure_diagnostics(res_fail)
    assert "FAILED" in diag
    assert "test_ok" in diag


def test_evaluate_missing_workspace(tmp_path: Path):
    res = evaluate_workspace(tmp_path / "nonexistent", tmp_path / "missing.py")
    assert res.passed is False
    assert res.error_message is not None


def test_evaluation_result_pass_rate_zero_when_empty():
    r = EvaluationResult(passed=False, exit_code=5)
    assert r.total_executed == 0
    assert r.pass_rate == 0.0


def test_evaluate_cross_directory_eval_test(tmp_path: Path):
    ws = tmp_path / "deep" / "nested" / "workspace"
    (ws / "src").mkdir(parents=True)
    (ws / "src" / "mod.py").write_text("VALUE = 42\n", encoding="utf-8")

    eval_dir = tmp_path / "separate_eval_dir"
    eval_dir.mkdir(parents=True)
    eval_file = eval_dir / "test_mod.py"
    eval_file.write_text("from mod import VALUE\ndef test_val(): assert VALUE == 42\n", encoding="utf-8")

    res = evaluate_workspace(ws, eval_file)
    assert res.passed is True
    assert res.passed_count == 1
