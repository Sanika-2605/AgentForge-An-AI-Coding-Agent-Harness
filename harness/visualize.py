"""Generate comparison charts strictly from actual AgentForge experiment data."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from harness.metrics import compute_summary

_MODE_COLORS = {
    "baseline": "#64748b",
    "enhanced": "#2563eb",
}


def generate_comparison_charts(
    records: list[dict[str, Any]],
    charts_dir: Path,
) -> list[Path]:
    """Generate four comparison charts from real experiment records.

    Charts produced:
    1. `success_rate_comparison.png` — Task success rate & avg test pass rate
    2. `execution_time_comparison.png` — Mean execution time per task & overall
    3. `token_consumption_comparison.png` — Average token usage (or explicit N/A notice)
    4. `variance_across_runs.png` — Spread / variance of duration & pass rate across runs
    """
    if not records:
        raise ValueError("Cannot generate charts from empty experiment records.")

    charts_dir.mkdir(parents=True, exist_ok=True)
    summary = compute_summary(records)
    modes = [m for m in ("baseline", "enhanced") if m in summary["modes"]]
    if not modes:
        modes = sorted(summary["modes"].keys())

    created: list[Path] = []

    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
            "axes.grid": True,
            "grid.alpha": 0.25,
            "figure.facecolor": "white",
        }
    )

    # 1. Success Rate & Test Pass Rate
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(modes))
    width = 0.34
    task_rates = [(summary["modes"][m]["task_success_rate"] or 0.0) * 100 for m in modes]
    test_rates = [(summary["modes"][m]["mean_test_pass_rate"] or 0.0) * 100 for m in modes]

    b1 = ax.bar(x - width / 2, task_rates, width, label="Task Success Rate (%)", color="#2563eb")
    b2 = ax.bar(x + width / 2, test_rates, width, label="Avg Test Pass Rate (%)", color="#10b981")
    ax.set_ylabel("Percentage (%)")
    ax.set_ylim(0, 115)
    ax.set_xticks(x)
    ax.set_xticklabels([m.capitalize() for m in modes])
    ax.set_title("Baseline vs Enhanced: Success Rate & Test Pass Rate")
    ax.legend(loc="upper left")
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(f"{h:.1f}%", xy=(bar.get_x() + bar.get_width() / 2, h), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=9)
    p1 = charts_dir / "success_rate_comparison.png"
    fig.tight_layout()
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    created.append(p1)

    # 2. Execution Time by Task
    task_ids = sorted(summary["per_task"].keys())
    fig, ax = plt.subplots(figsize=(10, 5.2))
    xt = np.arange(len(task_ids))
    bar_w = 0.36 if len(modes) == 2 else 0.55
    for idx, m in enumerate(modes):
        offset = (idx - (len(modes) - 1) / 2) * bar_w
        means = [
            summary["per_task"][t].get(m, {}).get("mean_duration_seconds") or 0.0
            for t in task_ids
        ]
        stds = [
            summary["per_task"][t].get(m, {}).get("std_duration_seconds") or 0.0
            for t in task_ids
        ]
        ax.bar(
            xt + offset,
            means,
            bar_w,
            yerr=stds if any(s > 0 for s in stds) else None,
            capsize=4,
            label=m.capitalize(),
            color=_MODE_COLORS.get(m, "#0ea5e9"),
        )
    ax.set_ylabel("Wall-clock Execution Time (s)")
    ax.set_xticks(xt)
    ax.set_xticklabels(task_ids, rotation=20, ha="right")
    ax.set_title("Execution Time per Benchmark Task (Mean ± Std)")
    ax.legend()
    p2 = charts_dir / "execution_time_comparison.png"
    fig.tight_layout()
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    created.append(p2)

    # 3. Token Consumption
    fig, ax = plt.subplots(figsize=(10, 5.2))
    has_any_tokens = any(summary["modes"][m]["mean_total_tokens"] is not None for m in modes)
    if has_any_tokens:
        for idx, m in enumerate(modes):
            offset = (idx - (len(modes) - 1) / 2) * bar_w
            tok_means = [
                summary["per_task"][t].get(m, {}).get("mean_total_tokens") or 0.0
                for t in task_ids
            ]
            bars = ax.bar(
                xt + offset,
                tok_means,
                bar_w,
                label=m.capitalize(),
                color=_MODE_COLORS.get(m, "#8b5cf6"),
            )
            for bar in bars:
                h = bar.get_height()
                if h > 0:
                    ax.annotate(f"{int(h):,}", xy=(bar.get_x() + bar.get_width() / 2, h), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
        ax.set_ylabel("Average Total Tokens")
        ax.set_xticks(xt)
        ax.set_xticklabels(task_ids, rotation=20, ha="right")
        ax.set_title("Average Token Consumption per Benchmark Task")
        ax.legend()
    else:
        ax.text(0.5, 0.5, "Token usage unavailable in recorded OpenCode output", ha="center", va="center", fontsize=12, transform=ax.transAxes)
        ax.set_title("Token Consumption (N/A)")
        ax.set_xticks([])
        ax.set_yticks([])
    p3 = charts_dir / "token_consumption_comparison.png"
    fig.tight_layout()
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    created.append(p3)

    # 4. Variance Across Runs (Duration distribution & Test Pass Rate spread)
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.8))
    dur_groups = [[float(r.get("total_duration_seconds", 0.0)) for r in records if r.get("mode") == m] for m in modes]
    rate_groups = [[float(r.get("test_pass_rate", 0.0)) * 100 for r in records if r.get("mode") == m] for m in modes]

    bp1 = axes[0].boxplot(dur_groups, labels=[m.capitalize() for m in modes], patch_artist=True)
    for patch, m in zip(bp1["boxes"], modes):
        patch.set_facecolor(_MODE_COLORS.get(m, "#64748b"))
        patch.set_alpha(0.6)
    axes[0].set_ylabel("Execution Time (s)")
    axes[0].set_title("Execution Time Variance Across Runs")

    bp2 = axes[1].boxplot(rate_groups, labels=[m.capitalize() for m in modes], patch_artist=True)
    for patch, m in zip(bp2["boxes"], modes):
        patch.set_facecolor(_MODE_COLORS.get(m, "#2563eb"))
        patch.set_alpha(0.6)
    axes[1].set_ylabel("Test Pass Rate (%)")
    axes[1].set_ylim(-5, 110)
    axes[1].set_title("Test Pass Rate Variance Across Runs")

    fig.suptitle("Run-to-Run Variance: Baseline vs Enhanced", fontweight="bold")
    p4 = charts_dir / "variance_across_runs.png"
    fig.tight_layout()
    fig.savefig(p4, dpi=150)
    plt.close(fig)
    created.append(p4)

    return created
