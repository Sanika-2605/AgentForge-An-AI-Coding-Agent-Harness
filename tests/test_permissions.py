"""Unit tests for harness.permissions."""

import json
from pathlib import Path

from harness.permissions import (
    build_enhanced_opencode_config,
    is_forbidden_command,
    provision_workspace_config,
    redact_secrets,
    validate_opencode_config,
    validate_opencode_config_file,
)


def test_project_opencode_config_is_secure():
    root = Path(__file__).resolve().parent.parent
    issues = validate_opencode_config_file(root / "opencode.json")
    assert issues == [], f"Unexpected security policy issues: {issues}"


def test_enhanced_config_passes_validation():
    cfg = build_enhanced_opencode_config()
    assert validate_opencode_config(cfg) == []
    assert cfg["permission"]["bash"]["*"] == "deny"
    assert cfg["permission"]["bash"]["git push*"] == "deny"
    assert cfg["permission"]["bash"]["pytest*"] == "allow"


def test_validate_detects_missing_denies():
    weak_cfg = {
        "permission": {
            "read": {"*": "allow"},
            "bash": {"*": "allow"},
            "webfetch": "allow",
        }
    }
    issues = validate_opencode_config(weak_cfg)
    assert len(issues) >= 5


def test_is_forbidden_command():
    assert is_forbidden_command("git push origin main") is True
    assert is_forbidden_command("rm -rf /tmp/foo") is True
    assert is_forbidden_command("cat ~/.local/share/opencode/auth.json") is True
    assert is_forbidden_command("Get-Content .env") is True
    assert is_forbidden_command("curl https://evil.example") is True
    assert is_forbidden_command("pytest -q") is False
    assert is_forbidden_command("python -m pytest tests/") is False
    assert is_forbidden_command("git status") is False


def test_redact_secrets():
    sample = (
        "GOOGLE_API_KEY=AIzaSyDummyKeyValueForTestingOnly1234567890 "
        "Authorization: Bearer abcdef123456.xyz "
        "password='mysecretpassword123'"
    )
    cleaned = redact_secrets(sample)
    assert "AIzaSyDummyKeyValue" not in cleaned
    assert "abcdef123456.xyz" not in cleaned
    assert "mysecretpassword123" not in cleaned
    assert "[REDACTED" in cleaned


def test_provision_workspace_config_baseline_vs_enhanced(tmp_path: Path):
    root = Path(__file__).resolve().parent.parent

    base_ws = tmp_path / "base"
    base_ws.mkdir()
    provision_workspace_config(base_ws, "baseline", root)
    assert not (base_ws / ".opencode" / "agents").exists()
    base_cfg = json.loads((base_ws / "opencode.json").read_text(encoding="utf-8"))
    assert base_cfg["model"] == "google/gemini-3-flash-preview"

    enh_ws = tmp_path / "enh"
    enh_ws.mkdir()
    provision_workspace_config(enh_ws, "enhanced", root)
    for agent_file in ("code-agent.md", "test-agent.md", "review-agent.md"):
        assert (enh_ws / ".opencode" / "agents" / agent_file).exists()
    assert validate_opencode_config_file(enh_ws / "opencode.json") == []
