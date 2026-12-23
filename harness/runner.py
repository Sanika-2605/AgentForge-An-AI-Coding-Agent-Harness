"""Headless OpenCode subprocess runner with JSON event parsing and workspace cloning."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from harness import DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS, VERIFIED_MODEL_PRICING_PER_1M
from harness.permissions import provision_workspace_config, redact_secrets


@dataclass
class TokenUsage:
    """Aggregated token usage captured from OpenCode JSON events.

    Fields remain None when unavailable from OpenCode output (never fabricated).
    """

    input: int | None = None
    output: int | None = None
    reasoning: int | None = None
    cache_read: int | None = None
    cache_write: int | None = None
    total: int | None = None

    def is_available(self) -> bool:
        return any(
            v is not None
            for v in (self.input, self.output, self.reasoning, self.cache_read, self.cache_write, self.total)
        )

    def add(self, other: "TokenUsage") -> None:
        for attr in ("input", "output", "reasoning", "cache_read", "cache_write", "total"):
            ov = getattr(other, attr)
            if ov is not None:
                cv = getattr(self, attr)
                setattr(self, attr, (cv or 0) + ov)

    def to_dict(self) -> dict[str, int | None]:
        return asdict(self)


@dataclass
class AgentRunResult:
    """Result of a single headless OpenCode CLI invocation."""

    mode: str
    model: str
    agent: str | None
    command: list[str]
    exit_code: int
    duration_seconds: float
    stdout: str
    stderr: str
    session_id: str | None = None
    assistant_text: str = ""
    tokens: TokenUsage = field(default_factory=TokenUsage)
    cost_usd: float | None = None
    cost_source: str | None = None  # "opencode_reported" | "estimated_from_pricing" | None
    timed_out: bool = False
    error_message: str | None = None
    event_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "model": self.model,
            "agent": self.agent,
            "command": self.command,
            "exit_code": self.exit_code,
            "duration_seconds": self.duration_seconds,
            "session_id": self.session_id,
            "assistant_text": self.assistant_text,
            "tokens": self.tokens.to_dict(),
            "cost_usd": self.cost_usd,
            "cost_source": self.cost_source,
            "timed_out": self.timed_out,
            "error_message": self.error_message,
            "event_count": self.event_count,
            "stdout_tail": self.stdout[-2000:] if self.stdout else "",
            "stderr_tail": self.stderr[-2000:] if self.stderr else "",
        }


def resolve_opencode_executable() -> str:
    """Locate the installed OpenCode CLI executable safely.

    On Windows, npm/nvm installs a `.CMD` shim which can mangle multiline prompts
    or shell metacharacters. When a `.CMD` shim is found, prefer the underlying
    native `opencode.exe` binary so `subprocess.run(..., shell=False)` is exact.
    """
    found = shutil.which("opencode")
    if not found:
        raise FileNotFoundError(
            "OpenCode CLI ('opencode') was not found on PATH. "
            "Install OpenCode and verify with `opencode --version`."
        )
    found_path = Path(found)
    if found_path.suffix.lower() in (".cmd", ".bat"):
        candidates = (
            found_path.parent / "node_modules" / "opencode-ai" / "bin" / "opencode.exe",
            found_path.parent / "node_modules" / "opencode-ai" / "node_modules" / "opencode-windows-x64" / "bin" / "opencode.exe",
        )
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
    return found


def build_opencode_command(
    prompt: str,
    model: str = DEFAULT_MODEL,
    agent: str | None = None,
    session_id: str | None = None,
    workspace: Path | None = None,
    executable: str | None = None,
    auto_approve: bool = False,
) -> list[str]:
    """Build a safe argv list verified against OpenCode 1.19.6 `opencode run --help`."""
    exe = executable or resolve_opencode_executable()
    cmd = [exe, "run", "--model", model, "--format", "json"]
    if agent:
        cmd.extend(["--agent", agent])
    if session_id:
        cmd.extend(["--session", session_id])
    if workspace is not None:
        cmd.extend(["--dir", str(workspace.resolve())])
    if auto_approve:
        cmd.append("--auto")
    cmd.append(prompt)
    return cmd


def estimate_cost_from_tokens(model: str, tokens: TokenUsage) -> float | None:
    """Estimate USD cost using verified OpenCode pricing if tokens are available."""
    pricing = VERIFIED_MODEL_PRICING_PER_1M.get(model)
    if not pricing or not tokens.is_available():
        return None
    inp = tokens.input or 0
    out = (tokens.output or 0) + (tokens.reasoning or 0)
    cache_read = tokens.cache_read or 0
    cache_write = tokens.cache_write or 0
    cost = (
        inp * pricing["input"]
        + out * pricing["output"]
        + cache_read * pricing["cache_read"]
        + cache_write * pricing["cache_write"]
    ) / 1_000_000.0
    return round(cost, 8)


def parse_opencode_json_events(stdout: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    """Parse newline-delimited JSON events emitted by `opencode run --format json`.

    Verified OpenCode 1.19.6 event types:
    - `step_start`: contains `sessionID`
    - `text`: contains `part.text`
    - `step_finish`: contains `part.tokens` and `part.cost`
    - `error`: error event payload
    """
    session_id: str | None = None
    text_chunks: list[str] = []
    tokens = TokenUsage()
    reported_cost: float = 0.0
    has_reported_cost = False
    errors: list[str] = []
    event_count = 0

    for line in stdout.splitlines():
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue

        event_count += 1
        if not session_id and isinstance(event.get("sessionID"), str):
            session_id = event["sessionID"]

        etype = event.get("type")
        part = event.get("part") if isinstance(event.get("part"), dict) else {}

        if etype == "text" and isinstance(part.get("text"), str):
            text_chunks.append(part["text"])
        elif etype == "step_finish":
            part_tokens = part.get("tokens")
            if isinstance(part_tokens, dict):
                cache = part_tokens.get("cache") if isinstance(part_tokens.get("cache"), dict) else {}
                step_usage = TokenUsage(
                    input=_safe_int(part_tokens.get("input")),
                    output=_safe_int(part_tokens.get("output")),
                    reasoning=_safe_int(part_tokens.get("reasoning")),
                    cache_read=_safe_int(cache.get("read")),
                    cache_write=_safe_int(cache.get("write")),
                    total=_safe_int(part_tokens.get("total")),
                )
                tokens.add(step_usage)
            if isinstance(part.get("cost"), (int, float)):
                reported_cost += float(part["cost"])
                has_reported_cost = True
        elif etype == "error":
            err_payload = event.get("error") or part.get("error") or event
            errors.append(str(err_payload))

    if has_reported_cost:
        cost_usd: float | None = round(reported_cost, 8)
        cost_source: str | None = "opencode_reported"
    else:
        cost_usd = estimate_cost_from_tokens(model, tokens)
        cost_source = "estimated_from_pricing" if cost_usd is not None else None

    return {
        "session_id": session_id,
        "assistant_text": "\n".join(text_chunks).strip(),
        "tokens": tokens,
        "cost_usd": cost_usd,
        "cost_source": cost_source,
        "errors": errors,
        "event_count": event_count,
    }


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return None


def clone_sample_repo(
    sample_repo: Path,
    mode: str,
    project_root: Path,
    model: str = DEFAULT_MODEL,
    run_label: str = "run",
    base_temp_dir: Path | None = None,
) -> Path:
    """Create a fresh isolated copy of `sample_repo` outside the AgentForge repo tree.

    Placing workspaces under the OS temp directory prevents OpenCode from walking up
    and accidentally loading AgentForge's root `opencode.json` or `.opencode/agents/`
    during baseline runs.
    """
    if not sample_repo.exists():
        raise FileNotFoundError(f"Sample repository not found: {sample_repo}")

    parent = base_temp_dir or (Path(tempfile.gettempdir()) / "agentforge_workspaces")
    parent.mkdir(parents=True, exist_ok=True)
    safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in run_label)
    workspace = parent / f"{safe_label}_{mode}_{uuid.uuid4().hex[:8]}"
    shutil.copytree(
        sample_repo,
        workspace,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc"),
    )
    provision_workspace_config(workspace=workspace, mode=mode, project_root=project_root, model=model)
    return workspace


def run_opencode(
    prompt: str,
    workspace: Path,
    mode: str = "enhanced",
    model: str = DEFAULT_MODEL,
    agent: str | None = None,
    session_id: str | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    auto_approve: bool = False,
) -> AgentRunResult:
    """Execute OpenCode non-interactively in `workspace` with safe subprocess handling."""
    selected_agent = agent if agent is not None else ("code-agent" if mode == "enhanced" else None)
    try:
        cmd = build_opencode_command(
            prompt=prompt,
            model=model,
            agent=selected_agent,
            session_id=session_id,
            workspace=workspace,
            auto_approve=auto_approve,
        )
    except FileNotFoundError as exc:
        return AgentRunResult(
            mode=mode,
            model=model,
            agent=selected_agent,
            command=[],
            exit_code=-1,
            duration_seconds=0.0,
            stdout="",
            stderr="",
            error_message=str(exc),
        )

    start = time.perf_counter()
    try:
        # stdin=subprocess.DEVNULL is essential on Windows so OpenCode never blocks waiting for EOF.
        proc = subprocess.run(
            cmd,
            cwd=str(workspace.resolve()),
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
        clean_out = redact_secrets(raw_out)
        clean_err = redact_secrets(raw_err)
        parsed = parse_opencode_json_events(clean_out, model=model)
        return AgentRunResult(
            mode=mode,
            model=model,
            agent=selected_agent,
            command=cmd,
            exit_code=-1,
            duration_seconds=round(elapsed, 3),
            stdout=clean_out,
            stderr=clean_err,
            session_id=parsed["session_id"],
            assistant_text=parsed["assistant_text"],
            tokens=parsed["tokens"],
            cost_usd=parsed["cost_usd"],
            cost_source=parsed["cost_source"],
            timed_out=True,
            error_message=f"OpenCode timed out after {timeout_seconds}s",
            event_count=parsed["event_count"],
        )
    except OSError as exc:
        elapsed = time.perf_counter() - start
        return AgentRunResult(
            mode=mode,
            model=model,
            agent=selected_agent,
            command=cmd,
            exit_code=-1,
            duration_seconds=round(elapsed, 3),
            stdout="",
            stderr="",
            error_message=f"Failed to launch OpenCode: {exc}",
        )

    elapsed = time.perf_counter() - start
    clean_out = redact_secrets(proc.stdout)
    clean_err = redact_secrets(proc.stderr)
    parsed = parse_opencode_json_events(clean_out, model=model)

    error_msg: str | None = None
    if parsed["errors"]:
        error_msg = redact_secrets("; ".join(parsed["errors"]))
    elif proc.returncode != 0:
        snippet = (clean_err.strip() or clean_out.strip())[-500:]
        error_msg = f"OpenCode exited with code {proc.returncode}: {snippet}" if snippet else f"OpenCode exited with code {proc.returncode}"

    return AgentRunResult(
        mode=mode,
        model=model,
        agent=selected_agent,
        command=cmd,
        exit_code=proc.returncode,
        duration_seconds=round(elapsed, 3),
        stdout=clean_out,
        stderr=clean_err,
        session_id=parsed["session_id"],
        assistant_text=parsed["assistant_text"],
        tokens=parsed["tokens"],
        cost_usd=parsed["cost_usd"],
        cost_source=parsed["cost_source"],
        timed_out=False,
        error_message=error_msg,
        event_count=parsed["event_count"],
    )
