# AgentForge — AI Coding Agent Harness

**AgentForge** is a reproducible Python orchestration, evaluation, and benchmarking harness built around **OpenCode** and **Google Gemini** (`google/gemini-3-flash-preview`).

---

## Research Hypothesis

> **"Agent performance depends significantly on the harness, not just the underlying model."**

To test this hypothesis under controlled conditions, AgentForge evaluates the exact same model (`google/gemini-3-flash-preview`) across two configurations:

- **Baseline**: OpenCode + Gemini with default configuration (`build` agent, single attempt, no custom feedback orchestration, no custom agents).
- **Enhanced**: OpenCode + Gemini with specialized custom agents (`.opencode/agents/`), least-privilege permissions (`opencode.json`), objective out-of-workspace `pytest` grading, and an automated test-and-repair feedback loop (up to 3 correction attempts).

---

## Architecture

```mermaid
flowchart TD
    CLI["AgentForge CLI (harness/cli.py)"] --> Clone["Isolated Workspace Clone\n(fresh copy of sample-repo/)"]
    Clone --> Mode{"Execution Mode"}

    Mode -->|baseline| BaseCfg["Default OpenCode Config\n(pinned model only, build agent)"]
    Mode -->|enhanced| EnhCfg["Controlled Config + Custom Agents\n(code-agent, test-agent, review-agent)"]

    BaseCfg --> Runner["Headless Runner (harness/runner.py)\nopencode.exe run --format json"]
    EnhCfg --> Loop["Feedback Loop (harness/feedback.py)\nmax 3 correction attempts"]
    Loop --> Runner

    Runner --> Gemini["Google Gemini\ngoogle/gemini-3-flash-preview"]
    Gemini --> Runner
    Runner --> Eval["Objective Evaluator (harness/evaluator.py)\npytest on eval_tests/"]

    Eval -->|Pass or max retries reached| Metrics["Metrics & Exports (harness/metrics.py)\nexperiments.json + benchmark.csv"]
    Eval -->|Fail & retries left & enhanced| Diag["Failure Diagnostics\n(traceback + failed node IDs)"]
    Diag --> Loop

    Metrics --> Viz["Charts (harness/visualize.py)\nresults/charts/*.png"]
```

---

## Project Structure

```text
AgentForge-An-AI-Coding-Agent-Harness/
├── .opencode/
│   └── agents/
│       ├── code-agent.md       # Primary coding agent (minimal, focused fixes)
│       ├── test-agent.md       # Subagent for unit test writing & pytest diagnostics
│       └── review-agent.md     # Read-only code & security review subagent
├── harness/
│   ├── __init__.py             # Version, default model, verified OpenCode pricing
│   ├── cli.py                  # Unified CLI (verify-cli, run-task, run-prompt, benchmark, report)
│   ├── runner.py               # Safe subprocess OpenCode headless runner + JSON event parser
│   ├── evaluator.py            # Objective pytest runner + cross-dir Windows fix + diagnostics
│   ├── feedback.py             # Automated repair loop (max 3 retries) + quota fail-fast
│   ├── metrics.py              # Summary stats, variance, JSON/CSV export, Markdown tables
│   ├── permissions.py          # Security policy builder/validator, secret redaction, provisioning
│   └── visualize.py            # Matplotlib chart generation from real data only
├── tasks/
│   └── benchmark.json          # 6 objective tasks across 5 engineering categories
├── sample-repo/                # Deliberately buggy/incomplete Python package (`taskflow`)
├── eval_tests/                 # Out-of-workspace grading suites (prevents test tampering)
├── results/
│   ├── experiments.json        # Raw execution telemetry + summary statistics
│   ├── benchmark.csv           # Flat CSV export (`N/A` for unavailable metrics)
│   └── charts/                 # Generated comparison PNGs
├── tests/                      # 22 unit tests covering all harness modules
├── opencode.json               # Verified OpenCode 1.19.6 config & security policy
├── requirements.txt
├── README.md
└── .gitignore
```

---

## Technology Stack

- **Coding Agent CLI**: OpenCode (`1.19.6` verified)
- **LLM**: Google Gemini (`google/gemini-3-flash-preview`)
- **Orchestration & Evaluation**: Python 3.12, `subprocess`, `pytest`
- **Data & Visualization**: JSON, CSV, `numpy`, `pandas`, `matplotlib`
- **Version Control**: Git

---

## Installation Instructions (Windows PowerShell)

### 1. Prerequisites
- Python 3.10+ (tested on Python 3.12.3)
- Node.js + OpenCode CLI (`1.19.6`)
- Git

### 2. Install Python dependencies
```powershell
python -m pip install -r requirements.txt
```

### 3. Verify OpenCode and harness configuration
```powershell
opencode --version
opencode agent list
python -m harness.cli verify-cli
```

Expected output confirms:
- Native `opencode.exe` resolved (avoiding `.CMD` newline/quoting issues on Windows)
- Security policy checks pass for `opencode.json`
- All three custom agents (`code-agent`, `test-agent`, `review-agent`) are discovered

---

## Gemini Authentication

AgentForge **never** hardcodes API keys or reads/logs credentials. Authenticate using OpenCode's official provider login or environment variable:

```powershell
# Option A: Interactive OpenCode login (stores credentials outside the repo)
opencode auth login

# Verify provider status without printing keys
opencode auth list

# Option B: Environment variable for the current PowerShell session
$env:GOOGLE_GENERATIVE_AI_API_KEY = "<your-api-key>"
```

Confirm the target model is available:
```powershell
opencode models google | Select-String "gemini-3-flash-preview"
```

---

## Running Experiments

### Verify Harness Unit Tests
```powershell
python -m pytest tests -v
```

### Execute a Single Baseline Task
```powershell
python -m harness.cli run-task --task-id bugfix-pricing --mode baseline --timeout 240
```

### Execute a Single Enhanced Task (with Automated Feedback Loop)
```powershell
python -m harness.cli run-task --task-id bugfix-pricing --mode enhanced --max-retries 3 --timeout 240
```

Add `--review` to invoke the read-only `review-agent` after tests pass.

### Run an Ad-Hoc Prompt Against Any Workspace
```powershell
python -m harness.cli run-prompt --workspace .\sample-repo --mode enhanced --prompt "Summarize src/taskflow/pricing.py"
```

### Run the Full Baseline vs Enhanced Benchmark
```powershell
# Full 6-task suite, 2 repetitions per task/mode (recommended with billed API key)
python -m harness.cli benchmark --modes baseline enhanced --runs 2 --max-retries 3 --timeout 240

# Rate-limit-friendly single pass (adds cooldown between jobs)
python -m harness.cli benchmark --modes baseline enhanced --runs 1 --max-retries 3 --timeout 240 --cooldown 30

# Resume/append additional tasks later without overwriting existing results
python -m harness.cli benchmark --tasks validation-inputs feature-scheduler edgecase-lru-cache feature-ledger coverage-string-utils --modes baseline enhanced --runs 1 --cooldown 30 --append
```

### Regenerate CSV and Charts from Collected Results
```powershell
python -m harness.cli report --input results\experiments.json --csv results\benchmark.csv --charts-dir results\charts
```

---

## How the Automated Feedback Loop Works

In **Enhanced** mode (`harness/feedback.py`):

1. Send the coding task prompt to OpenCode using `--agent code-agent --format json`.
2. Capture `stdout`, `stderr`, exit code, wall-clock duration, `sessionID`, token usage (`input`, `output`, `reasoning`, `cache.read`, `cache.write`, `total`), and OpenCode-reported cost.
3. Run `pytest` objectively via `harness/evaluator.py` against the out-of-workspace grading suite in `eval_tests/`.
4. If exit code is `0`, failed/error counts are `0`, and at least one test executed → **STOP (PASS)**.
5. Otherwise, format actionable failure diagnostics (exit code, test summary, failing node IDs, trimmed traceback).
6. Send the diagnostics back to `code-agent`, reusing `--session <session_id>` so context is preserved.
7. Re-run `pytest`.
8. Stop when tests pass, when a hard daily API quota error is detected (fail-fast), or after **3 correction attempts** (1 initial + 3 retries = 4 max agent turns).

> **Strict Honesty Rule**: AgentForge never marks a run as successful unless `pytest` actually executes at least 1 test and exits with code `0` with zero failures/errors.

---

## Permission and Security Design

Configured in [opencode.json](opencode.json) and `.opencode/agents/*.md` (verified against OpenCode `1.19.6` v1 permission syntax and enforced by `harness/permissions.py`):

- **Secret Access Denied**: `read` blocks `*.env`, `*.env.*` (allowing `*.env.example`), `*.pem`, `*.key`, `*id_rsa*`, `*auth.json*`, `*credentials*`, and `*secrets*`.
- **Destructive Commands & Git Pushes Denied**: `bash` explicitly denies `git push*`, `git reset --hard*`, `git clean -fd*`, `rm -rf*`, `rm -r*`, `Remove-Item * -Recurse*`, `del /s*`, `rmdir /s*`, `curl *`, `wget *`, `Invoke-WebRequest*`, `printenv*`, `env`, and `Get-ChildItem Env:*`.
- **Network Tools Disabled**: `webfetch` and `websearch` are set to `"deny"`.
- **Least-Privilege Roles**:
  - `code-agent`: Read non-secrets, edit workspace files, run allowlisted verification/git read commands (`*` bash defaults to `deny`).
  - `test-agent`: Edit **only** `tests/*.py` and `tests/**/*.py`; run `pytest` and read-only git inspection.
  - `review-agent`: Strictly read-only (`edit: deny`), only `git status`, `git diff`, and `git log` allowed.
- **Secret Redaction**: `harness/permissions.py:redact_secrets()` sanitizes API keys, bearer tokens, and password assignments before writing logs or JSON/CSV exports.

---

## Benchmark Methodology

The benchmark suite in [tasks/benchmark.json](tasks/benchmark.json) evaluates 6 tasks against fresh, isolated clones of `sample-repo/` stored under `%TEMP%\agentforge_workspaces\` (outside the AgentForge repo tree so baseline runs never accidentally inherit root `opencode.json` or `.opencode/agents/`):

| Task ID | Category | Target File | Verification Criteria |
| :--- | :--- | :--- | :--- |
| `bugfix-pricing` | Bug fixing | `src/taskflow/pricing.py` | 18 pytest assertions (ROUND_HALF_UP, inclusive bulk tiers, multiplicative discounts, operation order, coupon clamping) |
| `validation-inputs` | Input validation | `src/taskflow/validators.py` | Email RFC-like rules, password complexity/username check, strict slugs, rejecting `bool`/float ports |
| `feature-scheduler` | Feature implementation | `src/taskflow/scheduler.py` | Deterministic Kahn's topo sort, cycle node reporting, parallel batches, critical path tie-breaking |
| `edgecase-lru-cache` | Edge-case handling | `src/taskflow/cache.py` | `capacity==0` no-op, `None` sentinel, TTL purge-before-evict, `__contains__` non-refresh |
| `feature-ledger` | Feature + bug fixing | `src/taskflow/ledger.py` | Atomic Decimal transfers, currency mismatch, overdraft limits, `rollback_last()` |
| `coverage-string-utils` | Test coverage | `tests/test_string_utils.py` | Tests pass, ≥90% stdlib `trace` line coverage, ≥2/3 injected mutants killed |

Initial state of `sample-repo/` (verified): `sample-repo/tests/test_smoke.py` passes (`2/2`), while `eval_tests/` fails as expected (`62 failed, 31 passed`).

### Verified Model Pricing
From `opencode models google --verbose` (OpenCode `1.19.6`, USD per 1M tokens):
- Input: `$0.50`
- Output (incl. reasoning): `$3.00`
- Cache read: `$0.05`
- Cache write: `$0.00`

OpenCode emits both exact token counts and `cost` in `--format json` `step_finish` events; missing values are recorded as `null` / `N/A` and never fabricated.

---

## Actual Results (Collected So Far)

> **Important Transparency Note**: During live pilot benchmarking, the configured Google Gemini API key hit its **Free Tier daily quota limit of 20 requests/day** (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, retry delay ~21h 47m) for `google/gemini-3-flash-preview`. No results were fabricated.

### Verified Real Observations

| Run | Mode | Model | Tests Passed | Task Success | Duration | Tokens (Total) | Cost (USD) | Notes |
| :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | :--- |
| Pilot smoke test (`bugfix-pricing`) | `enhanced` (`code-agent`) | `google/gemini-3-flash-preview` | 18 / 18 | Passed (manually re-verified via pytest) | Interrupted by rate-limit timeout on turn 2 | Not captured (task canceled before JSON summary) | N/A | `code-agent` fixed `src/taskflow/pricing.py` cleanly in 15s of edit time; multi-step retries hit Free Tier 5 RPM limit. |
| Saved run ([results/experiments.json](results/experiments.json)) | `baseline` (default `build`) | `google/gemini-3-flash-preview` | 5 / 18 (27.8%) | `False` | 91.7s | 22,975 | `$0.0156` (`opencode_reported`) | Re-evaluated cleanly after fixing Windows `My Documents` pytest rootdir bug; halted by Gemini Free Tier 20 RPD quota before editing `pricing.py`. |

### Engineering Findings Discovered During Live Execution
1. **Windows `stdin=subprocess.DEVNULL` is mandatory**: Without closing stdin, headless `opencode run` hangs indefinitely on Windows PowerShell/Python subprocesses.
2. **Invoke native `opencode.exe` instead of `opencode.CMD`**: npm/nvm's `.CMD` shim can mangle multiline prompts and shell metacharacters; `harness/runner.py` resolves the native binary while keeping `shell=False`.
3. **Windows pytest cross-directory collection bug**: Running pytest from `%TEMP%\...` against tests in `Downloads\...` caused pytest to walk up into `C:\Users\<user>\My Documents` and raise `FileNotFoundError`. Fixed in `harness/evaluator.py` with explicit `--rootdir`, `--confcutdir`, and `-o cache_dir=<workspace>/.pytest_cache`.
4. **Hard quota fail-fast**: Added `is_fatal_quota_error()` in `harness/feedback.py` so daily `RESOURCE_EXHAUSTED` errors stop immediately instead of wasting correction retries.

### Completing the Full Benchmark & Charts
Once your Gemini daily quota resets (or after switching to a billed API key), run:

```powershell
python -u -m harness.cli benchmark --modes baseline enhanced --runs 2 --max-retries 3 --timeout 240 --cooldown 30
```

This overwrites `results/experiments.json`, exports `results/benchmark.csv`, and generates all 4 comparison charts in `results/charts/`:
- `success_rate_comparison.png`
- `execution_time_comparison.png`
- `token_consumption_comparison.png`
- `variance_across_runs.png`

---

## Limitations and Future Improvements

- **API Quota Constraint**: Full multi-run statistical comparison (e.g., 6 tasks × 2 modes × 3 runs = 36 executions) requires a Gemini tier above the 5 RPM / 20 RPD Free Tier.
- **Comparison Charts Pending Full Dataset**: `harness/visualize.py` is implemented and unit-tested (4 PNGs generated), but `results/charts/` intentionally has no fake charts until a complete baseline-vs-enhanced dataset is collected.
- **Per-Tool-Call Telemetry**: Extending `parse_opencode_json_events()` to aggregate `tool_use` counts, edit counts, and permission-denial counts will enable deeper ablation analysis.
- **Containerized Sandboxing**: Moving isolated clones into Docker/WSL2 containers would provide OS-level filesystem and network isolation beyond OpenCode's rule-based permission engine.
- **Parallel Benchmark Workers**: With higher API rate limits, adding bounded concurrency in `harness/cli.py` will cut full benchmark wall-clock time significantly.
