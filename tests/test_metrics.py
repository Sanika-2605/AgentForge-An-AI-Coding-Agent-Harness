"""Unit tests for harness.metrics and harness.visualize."""

from pathlib import Path

from harness.metrics import (
    compute_summary,
    export_benchmark_csv,
    format_summary_markdown,
    save_experiments_json,
)
from harness.visualize import generate_comparison_charts


def _sample_records() -> list[dict]:
    return [
        {
            "task_id": "t1",
            "category": "bug_fixing",
            "mode": "baseline",
            "run_index": 1,
            "model": "google/gemini-3-flash-preview",
            "success": False,
            "attempts_used": 1,
            "max_retries": 0,
            "test_pass_rate": 0.5,
            "passed_tests": 2,
            "failed_tests": 2,
            "error_tests": 0,
            "total_tests": 4,
            "total_duration_seconds": 10.0,
            "tokens": {"input": 1000, "output": 200, "reasoning": 0, "cache_read": 0, "cache_write": 0, "total": 1200},
            "cost_usd": 0.0011,
            "cost_source": "opencode_reported",
        },
        {
            "task_id": "t1",
            "category": "bug_fixing",
            "mode": "enhanced",
            "run_index": 1,
            "model": "google/gemini-3-flash-preview",
            "success": True,
            "attempts_used": 2,
            "max_retries": 3,
            "test_pass_rate": 1.0,
            "passed_tests": 4,
            "failed_tests": 0,
            "error_tests": 0,
            "total_tests": 4,
            "total_duration_seconds": 18.0,
            "tokens": {"input": 2000, "output": 400, "reasoning": 100, "cache_read": 0, "cache_write": 0, "total": 2500},
            "cost_usd": 0.0025,
            "cost_source": "opencode_reported",
        },
        {
            "task_id": "t1",
            "category": "bug_fixing",
            "mode": "baseline",
            "run_index": 2,
            "model": "google/gemini-3-flash-preview",
            "success": True,
            "attempts_used": 1,
            "max_retries": 0,
            "test_pass_rate": 1.0,
            "passed_tests": 4,
            "failed_tests": 0,
            "error_tests": 0,
            "total_tests": 4,
            "total_duration_seconds": 12.0,
            "tokens": {"input": None, "output": None, "reasoning": None, "cache_read": None, "cache_write": None, "total": None},
            "cost_usd": None,
            "cost_source": None,
        },
    ]


def test_metrics_aggregation_and_exports(tmp_path: Path):
    records = _sample_records()
    summary = compute_summary(records)
    assert summary["modes"]["baseline"]["task_success_rate"] == 0.5
    assert summary["modes"]["enhanced"]["task_success_rate"] == 1.0
    assert summary["modes"]["baseline"]["token_coverage"] == "1/2"
    assert summary["modes"]["baseline"]["cost_coverage"] == "1/2"

    json_path = tmp_path / "experiments.json"
    save_experiments_json(records, json_path, metadata={"model": "google/gemini-3-flash-preview"})
    assert json_path.exists()

    csv_path = tmp_path / "benchmark.csv"
    export_benchmark_csv(records, csv_path)
    csv_text = csv_path.read_text(encoding="utf-8")
    assert "N/A" in csv_text  # unavailable tokens/cost explicitly marked

    md = format_summary_markdown(summary)
    assert "baseline" in md and "enhanced" in md


def test_generate_comparison_charts(tmp_path: Path):
    charts = generate_comparison_charts(_sample_records(), tmp_path / "charts")
    assert len(charts) == 4
    for chart in charts:
        assert chart.exists()
        assert chart.stat().st_size > 1000
