"""Unit tests for harness.runner."""

import json
from pathlib import Path

from harness.runner import (
    TokenUsage,
    build_opencode_command,
    clone_sample_repo,
    estimate_cost_from_tokens,
    parse_opencode_json_events,
)


def test_build_opencode_command_flags():
    cmd = build_opencode_command(
        prompt="Fix bug",
        model="google/gemini-3-flash-preview",
        agent="code-agent",
        session_id="ses_123",
        workspace=Path("."),
        executable="opencode.exe",
    )
    assert cmd[0] == "opencode.exe"
    assert cmd[1] == "run"
    assert "--model" in cmd and "google/gemini-3-flash-preview" in cmd
    assert "--format" in cmd and "json" in cmd
    assert "--agent" in cmd and "code-agent" in cmd
    assert "--session" in cmd and "ses_123" in cmd
    assert "--dir" in cmd
    assert cmd[-1] == "Fix bug"


def test_parse_opencode_json_events_real_schema():
    events = [
        {"type": "step_start", "sessionID": "ses_abc", "part": {"type": "step-start"}},
        {"type": "text", "sessionID": "ses_abc", "part": {"type": "text", "text": "Done!"}},
        {
            "type": "step_finish",
            "sessionID": "ses_abc",
            "part": {
                "type": "step-finish",
                "reason": "stop",
                "tokens": {"total": 1000, "input": 800, "output": 150, "reasoning": 50, "cache": {"read": 100, "write": 0}},
                "cost": 0.001005,
            },
        },
    ]
    stdout = "\n".join(json.dumps(e) for e in events)
    parsed = parse_opencode_json_events(stdout, model="google/gemini-3-flash-preview")
    assert parsed["session_id"] == "ses_abc"
    assert parsed["assistant_text"] == "Done!"
    assert parsed["tokens"].total == 1000
    assert parsed["tokens"].input == 800
    assert parsed["tokens"].output == 150
    assert parsed["tokens"].reasoning == 50
    assert parsed["tokens"].cache_read == 100
    assert parsed["cost_usd"] == 0.001005
    assert parsed["cost_source"] == "opencode_reported"
    assert parsed["event_count"] == 3


def test_parse_opencode_json_events_no_usage_never_fabricates():
    parsed = parse_opencode_json_events("plain text only", model="google/gemini-3-flash-preview")
    assert parsed["tokens"].is_available() is False
    assert parsed["tokens"].total is None
    assert parsed["cost_usd"] is None
    assert parsed["cost_source"] is None


def test_estimate_cost_from_tokens():
    tok = TokenUsage(input=1_000_000, output=1_000_000, reasoning=0, cache_read=0, cache_write=0, total=2_000_000)
    cost = estimate_cost_from_tokens("google/gemini-3-flash-preview", tok)
    assert cost == 3.5


def test_clone_sample_repo_isolated(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent
    ws = clone_sample_repo(
        sample_repo=root / "sample-repo",
        mode="enhanced",
        project_root=root,
        run_label="unit_test",
        base_temp_dir=tmp_path,
    )
    assert (ws / "src" / "taskflow" / "pricing.py").exists()
    assert (ws / ".opencode" / "agents" / "code-agent.md").exists()
    assert (ws / "opencode.json").exists()
