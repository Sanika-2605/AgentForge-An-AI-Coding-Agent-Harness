"""Command-line interface for AgentForge."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from harness import DEFAULT_MAX_RETRIES, DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS
from harness.feedback import execute_baseline_task, execute_enhanced_with_feedback
from harness.metrics import (
    export_benchmark_csv,
    format_summary_markdown,
    load_experiments_json,
    save_experiments_json,
)
from harness.permissions import (
    provision_workspace_config,
    validate_opencode_config_file,
)
from harness.runner import clone_sample_repo, resolve_opencode_executable, run_opencode
from harness.visualize import generate_comparison_charts

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_benchmark(benchmark_path: Path) -> dict[str, Any]:
    return json.loads(benchmark_path.read_text(encoding="utf-8"))


def _cmd_verify_cli(_args: argparse.Namespace) -> int:
    print("=== AgentForge Environment Verification ===")
    try:
        exe = resolve_opencode_executable()
        print(f"[OK] OpenCode executable: {exe}")
    except FileNotFoundError as exc:
        print(f"[FAIL] {exc}")
        return 1

    ver = subprocess.run(
        [exe, "--version"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    print(f"[OK] OpenCode version: {ver.stdout.strip()}")

    cfg_path = PROJECT_ROOT / "opencode.json"
    issues = validate_opencode_config_file(cfg_path)
    if issues:
        print(f"[WARN] Security policy issues in {cfg_path.name}:")
        for issue in issues:
            print(f"  - {issue}")
        return 1
    print(f"[OK] Security policy verified: {cfg_path}")

    for agent_name in ("code-agent.md", "test-agent.md", "review-agent.md"):
        agent_path = PROJECT_ROOT / ".opencode" / "agents" / agent_name
        if not agent_path.exists():
            print(f"[FAIL] Missing custom agent: {agent_path}")
            return 1
        print(f"[OK] Custom agent present: {agent_name}")

    return 0


def _cmd_run_task(args: argparse.Namespace) -> int:
    benchmark = _load_benchmark(Path(args.benchmark))
    tasks = {t["id"]: t for t in benchmark["tasks"]}
    if args.task_id not in tasks:
        print(f"Unknown task id: {args.task_id!r}. Available: {', '.join(tasks)}", file=sys.stderr)
        return 2

    task = tasks[args.task_id]
    sample_repo = PROJECT_ROOT / benchmark["sample_repo"]
    eval_test_path = PROJECT_ROOT / benchmark["eval_tests_dir"] / task["eval_test"]

    workspace = clone_sample_repo(
        sample_repo=sample_repo,
        mode=args.mode,
        project_root=PROJECT_ROOT,
        model=args.model,
        run_label=task["id"],
    )
    print(f"Running task '{task['id']}' [{args.mode}] in {workspace} ...")

    if args.mode == "baseline":
        res = execute_baseline_task(
            task_id=task["id"],
            category=task["category"],
            prompt=task["prompt"],
            workspace=workspace,
            eval_test_path=eval_test_path,
            model=args.model,
            timeout_seconds=args.timeout,
        )
    else:
        res = execute_enhanced_with_feedback(
            task_id=task["id"],
            category=task["category"],
            prompt=task["prompt"],
            workspace=workspace,
            eval_test_path=eval_test_path,
            model=args.model,
            max_retries=args.max_retries,
            timeout_seconds=args.timeout,
            run_review=args.review,
        )

    print(json.dumps(res.to_dict(), indent=2))
    return 0 if res.success else 1


def _cmd_run_prompt(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace).resolve()
    if not workspace.exists():
        print(f"Workspace does not exist: {workspace}", file=sys.stderr)
        return 2

    if args.mode == "enhanced" and not (workspace / ".opencode" / "agents").exists():
        provision_workspace_config(workspace, mode="enhanced", project_root=PROJECT_ROOT, model=args.model)

    if args.test_path:
        res = execute_enhanced_with_feedback(
            task_id="ad-hoc-prompt",
            category="ad_hoc",
            prompt=args.prompt,
            workspace=workspace,
            eval_test_path=Path(args.test_path).resolve(),
            model=args.model,
            max_retries=args.max_retries,
            timeout_seconds=args.timeout,
            run_review=args.review,
        ) if args.mode == "enhanced" else execute_baseline_task(
            task_id="ad-hoc-prompt",
            category="ad_hoc",
            prompt=args.prompt,
            workspace=workspace,
            eval_test_path=Path(args.test_path).resolve(),
            model=args.model,
            timeout_seconds=args.timeout,
        )
        print(json.dumps(res.to_dict(), indent=2))
        return 0 if res.success else 1

    run_res = run_opencode(
        prompt=args.prompt,
        workspace=workspace,
        mode=args.mode,
        model=args.model,
        agent=args.agent,
        timeout_seconds=args.timeout,
    )
    print(json.dumps(run_res.to_dict(), indent=2))
    return 0 if run_res.exit_code == 0 else 1


def _cmd_benchmark(args: argparse.Namespace) -> int:
    benchmark = _load_benchmark(Path(args.benchmark))
    sample_repo = PROJECT_ROOT / benchmark["sample_repo"]
    eval_dir = PROJECT_ROOT / benchmark["eval_tests_dir"]

    selected_tasks = benchmark["tasks"]
    if args.tasks:
        wanted = set(args.tasks)
        selected_tasks = [t for t in selected_tasks if t["id"] in wanted]
        if not selected_tasks:
            print(f"No matching tasks for: {args.tasks}", file=sys.stderr)
            return 2

    output_path = Path(args.output)
    csv_path = Path(args.csv)
    charts_dir = Path(args.charts_dir)

    existing_records: list[dict[str, Any]] = []
    if args.append and output_path.exists():
        existing_records = load_experiments_json(output_path).get("experiments", [])

    records: list[dict[str, Any]] = list(existing_records)
    metadata = {
        "model": args.model,
        "modes": args.modes,
        "runs_per_task": args.runs,
        "max_retries": args.max_retries,
        "timeout_seconds": args.timeout,
        "cooldown_seconds": args.cooldown,
        "benchmark_file": str(args.benchmark),
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    total_jobs = len(selected_tasks) * len(args.modes) * args.runs
    job_num = 0

    for run_idx in range(1, args.runs + 1):
        for task in selected_tasks:
            eval_test_path = eval_dir / task["eval_test"]
            for mode in args.modes:
                job_num += 1
                print(
                    f"[{job_num}/{total_jobs}] task={task['id']} mode={mode} run={run_idx} ...",
                    flush=True,
                )
                workspace = clone_sample_repo(
                    sample_repo=sample_repo,
                    mode=mode,
                    project_root=PROJECT_ROOT,
                    model=args.model,
                    run_label=f"{task['id']}_r{run_idx}",
                )
                if mode == "baseline":
                    result = execute_baseline_task(
                        task_id=task["id"],
                        category=task["category"],
                        prompt=task["prompt"],
                        workspace=workspace,
                        eval_test_path=eval_test_path,
                        run_index=run_idx,
                        model=args.model,
                        timeout_seconds=args.timeout,
                    )
                else:
                    result = execute_enhanced_with_feedback(
                        task_id=task["id"],
                        category=task["category"],
                        prompt=task["prompt"],
                        workspace=workspace,
                        eval_test_path=eval_test_path,
                        run_index=run_idx,
                        model=args.model,
                        max_retries=args.max_retries,
                        timeout_seconds=args.timeout,
                        run_review=args.review,
                    )

                rec = result.to_dict()
                records.append(rec)
                status = "PASS" if result.success else "FAIL"
                tok = result.tokens.total if result.tokens.total is not None else "N/A"
                cost = f"${result.cost_usd:.4f}" if result.cost_usd is not None else "N/A"
                print(
                    f"  -> {status} | tests={result.final_evaluation.passed_count}/{result.final_evaluation.total_executed} "
                    f"| attempts={result.attempts_used} | time={result.total_duration_seconds:.1f}s "
                    f"| tokens={tok} | cost={cost}",
                    flush=True,
                )
                # Checkpoint after every run so partial progress is never lost.
                save_experiments_json(records, output_path, metadata=metadata)
                export_benchmark_csv(records, csv_path)

                if args.cooldown > 0 and job_num < total_jobs:
                    print(f"  (cooling down {args.cooldown}s for API rate limit...)", flush=True)
                    time.sleep(args.cooldown)

    payload = save_experiments_json(records, output_path, metadata=metadata)
    export_benchmark_csv(records, csv_path)
    charts = generate_comparison_charts(records, charts_dir)

    print("\n=== Benchmark Summary ===")
    print(format_summary_markdown(payload["summary"]))
    print(f"\nSaved JSON: {output_path}")
    print(f"Saved CSV:  {csv_path}")
    print(f"Saved Charts: {', '.join(str(c) for c in charts)}")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    data = load_experiments_json(Path(args.input))
    records = data.get("experiments", [])
    if not records:
        print("No experiments found in input JSON.", file=sys.stderr)
        return 1
    export_benchmark_csv(records, Path(args.csv))
    charts = generate_comparison_charts(records, Path(args.charts_dir))
    print(format_summary_markdown(data.get("summary", {})))
    print(f"\nExported CSV: {args.csv}")
    print(f"Generated charts: {', '.join(str(c) for c in charts)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentforge",
        description="AgentForge — AI Coding Agent Harness for OpenCode + Google Gemini",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser("verify-cli", help="Verify OpenCode CLI and security config")
    p_verify.set_defaults(func=_cmd_verify_cli)

    p_task = sub.add_parser("run-task", help="Run a single benchmark task in an isolated workspace")
    p_task.add_argument("--task-id", required=True)
    p_task.add_argument("--mode", choices=("baseline", "enhanced"), default="enhanced")
    p_task.add_argument("--benchmark", default=str(PROJECT_ROOT / "tasks" / "benchmark.json"))
    p_task.add_argument("--model", default=DEFAULT_MODEL)
    p_task.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    p_task.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    p_task.add_argument("--review", action="store_true", help="Run read-only review-agent on passing solutions")
    p_task.set_defaults(func=_cmd_run_task)

    p_prompt = sub.add_parser("run-prompt", help="Run an ad-hoc coding prompt against a workspace")
    p_prompt.add_argument("--prompt", required=True)
    p_prompt.add_argument("--workspace", required=True)
    p_prompt.add_argument("--mode", choices=("baseline", "enhanced"), default="enhanced")
    p_prompt.add_argument("--agent", default=None)
    p_prompt.add_argument("--test-path", default=None)
    p_prompt.add_argument("--model", default=DEFAULT_MODEL)
    p_prompt.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    p_prompt.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    p_prompt.add_argument("--review", action="store_true")
    p_prompt.set_defaults(func=_cmd_run_prompt)

    p_bench = sub.add_parser("benchmark", help="Run baseline vs enhanced benchmark suite")
    p_bench.add_argument("--modes", nargs="+", choices=("baseline", "enhanced"), default=["baseline", "enhanced"])
    p_bench.add_argument("--runs", type=int, default=2, help="Number of repetitions per task per mode")
    p_bench.add_argument("--tasks", nargs="*", default=None, help="Optional subset of task IDs")
    p_bench.add_argument("--benchmark", default=str(PROJECT_ROOT / "tasks" / "benchmark.json"))
    p_bench.add_argument("--model", default=DEFAULT_MODEL)
    p_bench.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    p_bench.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    p_bench.add_argument("--cooldown", type=int, default=0, help="Seconds to sleep between runs (useful for free-tier RPM limits)")
    p_bench.add_argument("--review", action="store_true")
    p_bench.add_argument("--append", action="store_true", help="Append to existing experiments.json")
    p_bench.add_argument("--output", default=str(PROJECT_ROOT / "results" / "experiments.json"))
    p_bench.add_argument("--csv", default=str(PROJECT_ROOT / "results" / "benchmark.csv"))
    p_bench.add_argument("--charts-dir", default=str(PROJECT_ROOT / "results" / "charts"))
    p_bench.set_defaults(func=_cmd_benchmark)

    p_rep = sub.add_parser("report", help="Regenerate CSV and charts from experiments.json")
    p_rep.add_argument("--input", default=str(PROJECT_ROOT / "results" / "experiments.json"))
    p_rep.add_argument("--csv", default=str(PROJECT_ROOT / "results" / "benchmark.csv"))
    p_rep.add_argument("--charts-dir", default=str(PROJECT_ROOT / "results" / "charts"))
    p_rep.set_defaults(func=_cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
