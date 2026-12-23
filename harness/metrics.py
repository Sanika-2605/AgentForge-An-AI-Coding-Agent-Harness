"""Metrics aggregation, JSON/CSV persistence, and summary reporting."""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path
from typing import Any


def _mean_or_none(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 4) if values else None


def _stdev_or_none(values: list[float]) -> float | None:
    if len(values) < 2:
        return 0.0 if len(values) == 1 else None
    return round(statistics.stdev(values), 4)


def _var_or_none(values: list[float]) -> float | None:
    if len(values) < 2:
        return 0.0 if len(values) == 1 else None
    return round(statistics.variance(values), 4)


def compute_mode_summary(records: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    """Compute aggregate statistics for a single execution mode ('baseline' or 'enhanced')."""
    subset = [r for r in records if r.get("mode") == mode]
    if not subset:
        return {
            "mode": mode,
            "num_runs": 0,
            "task_success_rate": None,
            "mean_test_pass_rate": None,
            "mean_duration_seconds": None,
            "std_duration_seconds": None,
            "var_duration_seconds": None,
            "mean_attempts_used": None,
            "mean_total_tokens": None,
            "total_tokens": None,
            "std_total_tokens": None,
            "mean_cost_usd": None,
            "total_cost_usd": None,
            "token_coverage": "0/0",
            "cost_coverage": "0/0",
        }

    successes = [1.0 if r.get("success") else 0.0 for r in subset]
    pass_rates = [float(r.get("test_pass_rate", 0.0)) for r in subset]
    durations = [float(r.get("total_duration_seconds", 0.0)) for r in subset]
    attempts = [float(r.get("attempts_used", 1)) for r in subset]

    token_values: list[float] = []
    for r in subset:
        tok = r.get("tokens") or {}
        val = tok.get("total")
        if val is None and (tok.get("input") is not None or tok.get("output") is not None):
            val = (tok.get("input") or 0) + (tok.get("output") or 0) + (tok.get("reasoning") or 0)
        if val is not None:
            token_values.append(float(val))

    cost_values = [float(r["cost_usd"]) for r in subset if r.get("cost_usd") is not None]

    # Per-task variance across repeated runs (if any task has >= 2 runs).
    by_task: dict[str, list[float]] = {}
    for r in subset:
        tid = str(r.get("task_id", "unknown"))
        by_task.setdefault(tid, []).append(1.0 if r.get("success") else 0.0)
    per_task_success_vars = [
        statistics.variance(vals) for vals in by_task.values() if len(vals) >= 2
    ]

    return {
        "mode": mode,
        "num_runs": len(subset),
        "task_success_rate": _mean_or_none(successes),
        "std_success_rate": _stdev_or_none(successes),
        "mean_within_task_success_variance": _mean_or_none(per_task_success_vars),
        "mean_test_pass_rate": _mean_or_none(pass_rates),
        "mean_duration_seconds": _mean_or_none(durations),
        "std_duration_seconds": _stdev_or_none(durations),
        "var_duration_seconds": _var_or_none(durations),
        "mean_attempts_used": _mean_or_none(attempts),
        "mean_total_tokens": round(statistics.fmean(token_values), 1) if token_values else None,
        "total_tokens": int(sum(token_values)) if token_values else None,
        "std_total_tokens": round(statistics.stdev(token_values), 1) if len(token_values) >= 2 else (0.0 if len(token_values) == 1 else None),
        "mean_cost_usd": round(statistics.fmean(cost_values), 6) if cost_values else None,
        "total_cost_usd": round(sum(cost_values), 6) if cost_values else None,
        "token_coverage": f"{len(token_values)}/{len(subset)}",
        "cost_coverage": f"{len(cost_values)}/{len(subset)}",
    }


def compute_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Build complete summary across all present modes and per-task breakdowns."""
    modes = sorted({str(r.get("mode")) for r in records if r.get("mode")})
    mode_summaries = {m: compute_mode_summary(records, m) for m in modes}

    task_ids = sorted({str(r.get("task_id")) for r in records if r.get("task_id")})
    per_task: dict[str, dict[str, Any]] = {}
    for tid in task_ids:
        entry: dict[str, Any] = {}
        for m in modes:
            runs = [r for r in records if r.get("task_id") == tid and r.get("mode") == m]
            if not runs:
                continue
            successes = [1.0 if r.get("success") else 0.0 for r in runs]
            pass_rates = [float(r.get("test_pass_rate", 0.0)) for r in runs]
            durations = [float(r.get("total_duration_seconds", 0.0)) for r in runs]
            tok_vals = [
                float(r["tokens"]["total"])
                for r in runs
                if isinstance(r.get("tokens"), dict) and r["tokens"].get("total") is not None
            ]
            cost_vals = [float(r["cost_usd"]) for r in runs if r.get("cost_usd") is not None]
            entry[m] = {
                "runs": len(runs),
                "success_rate": _mean_or_none(successes),
                "mean_test_pass_rate": _mean_or_none(pass_rates),
                "mean_duration_seconds": _mean_or_none(durations),
                "std_duration_seconds": _stdev_or_none(durations),
                "mean_total_tokens": round(statistics.fmean(tok_vals), 1) if tok_vals else None,
                "mean_cost_usd": round(statistics.fmean(cost_vals), 6) if cost_vals else None,
            }
        per_task[tid] = entry

    return {
        "total_records": len(records),
        "modes": mode_summaries,
        "per_task": per_task,
    }


def save_experiments_json(
    records: list[dict[str, Any]],
    output_path: Path,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist raw experiment records and computed summary to `experiments.json`."""
    summary = compute_summary(records)
    payload = {
        "metadata": metadata or {},
        "summary": summary,
        "experiments": records,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def load_experiments_json(input_path: Path) -> dict[str, Any]:
    """Load an experiments JSON file created by AgentForge."""
    return json.loads(input_path.read_text(encoding="utf-8"))


CSV_COLUMNS = [
    "task_id",
    "category",
    "mode",
    "run_index",
    "model",
    "success",
    "attempts_used",
    "max_retries",
    "test_pass_rate",
    "passed_tests",
    "failed_tests",
    "error_tests",
    "total_tests",
    "total_duration_seconds",
    "tokens_input",
    "tokens_output",
    "tokens_reasoning",
    "tokens_cache_read",
    "tokens_cache_write",
    "tokens_total",
    "cost_usd",
    "cost_source",
    "session_id",
    "error_message",
    "timestamp_utc",
]


def export_benchmark_csv(records: list[dict[str, Any]], csv_path: Path) -> Path:
    """Export experiment records to a flat CSV file (`N/A` for unavailable metrics)."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for r in records:
            tok = r.get("tokens") or {}
            writer.writerow(
                {
                    "task_id": r.get("task_id"),
                    "category": r.get("category"),
                    "mode": r.get("mode"),
                    "run_index": r.get("run_index"),
                    "model": r.get("model"),
                    "success": r.get("success"),
                    "attempts_used": r.get("attempts_used"),
                    "max_retries": r.get("max_retries"),
                    "test_pass_rate": r.get("test_pass_rate"),
                    "passed_tests": r.get("passed_tests"),
                    "failed_tests": r.get("failed_tests"),
                    "error_tests": r.get("error_tests"),
                    "total_tests": r.get("total_tests"),
                    "total_duration_seconds": r.get("total_duration_seconds"),
                    "tokens_input": tok.get("input") if tok.get("input") is not None else "N/A",
                    "tokens_output": tok.get("output") if tok.get("output") is not None else "N/A",
                    "tokens_reasoning": tok.get("reasoning") if tok.get("reasoning") is not None else "N/A",
                    "tokens_cache_read": tok.get("cache_read") if tok.get("cache_read") is not None else "N/A",
                    "tokens_cache_write": tok.get("cache_write") if tok.get("cache_write") is not None else "N/A",
                    "tokens_total": tok.get("total") if tok.get("total") is not None else "N/A",
                    "cost_usd": r.get("cost_usd") if r.get("cost_usd") is not None else "N/A",
                    "cost_source": r.get("cost_source") or "N/A",
                    "session_id": r.get("session_id") or "N/A",
                    "error_message": (r.get("error_message") or "").replace("\n", " "),
                    "timestamp_utc": r.get("timestamp_utc") or "",
                }
            )
    return csv_path


def format_summary_markdown(summary: dict[str, Any]) -> str:
    """Format a Markdown comparison table from computed summary statistics."""
    modes = summary.get("modes", {})
    if not modes:
        return "No experiment results available."

    def _fmt(val: Any, suffix: str = "", pct: bool = False, decimals: int = 2) -> str:
        if val is None:
            return "N/A"
        if pct:
            return f"{val * 100:.1f}%"
        if isinstance(val, float):
            return f"{val:.{decimals}f}{suffix}"
        return f"{val}{suffix}"

    lines = [
        "| Mode | Runs | Task Success Rate | Avg Test Pass Rate | Avg Time (s) | Time Std (s) | Avg Attempts | Avg Tokens | Total Cost (USD) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for mode_name in sorted(modes.keys()):
        m = modes[mode_name]
        lines.append(
            f"| {mode_name} | {m['num_runs']} | {_fmt(m['task_success_rate'], pct=True)} | "
            f"{_fmt(m['mean_test_pass_rate'], pct=True)} | {_fmt(m['mean_duration_seconds'])} | "
            f"{_fmt(m['std_duration_seconds'])} | {_fmt(m['mean_attempts_used'])} | "
            f"{_fmt(m['mean_total_tokens'], decimals=0)} | {_fmt(m['total_cost_usd'], decimals=4)} |"
        )
    return "\n".join(lines)
