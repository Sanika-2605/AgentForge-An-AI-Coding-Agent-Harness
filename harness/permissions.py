"""Permission policies, security validation, and secret redaction for AgentForge."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from harness import DEFAULT_MODEL

# Patterns considered destructive, exfiltrative, or unsafe for autonomous coding agents.
FORBIDDEN_BASH_PATTERNS: tuple[str, ...] = (
    r"\bgit\s+push\b",
    r"\bgit\s+reset\s+--hard\b",
    r"\bgit\s+clean\s+-[a-z]*f",
    r"\brm\s+-[a-z]*r[a-z]*f",
    r"\brm\s+-[a-z]*f[a-z]*r",
    r"\brm\s+-r\b",
    r"\bremove-item\b.*-recurse\b",
    r"\bdel\s+/[sq]",
    r"\brmdir\s+/[sq]",
    r"\bformat\s+[a-z]:",
    r"\bcurl\b",
    r"\bwget\b",
    r"\binvoke-webrequest\b",
    r"\bauth\.json\b",
    r"\.env\b(?!\.example)",
    r"\.ssh\b",
    r"\bprintenv\b",
    r"\bget-childitem\s+env:",
)

SECRET_READ_DENY_PATTERNS: tuple[str, ...] = (
    "*.env",
    "*.env.*",
    "*.pem",
    "*.key",
    "*id_rsa*",
    "*auth.json*",
    "*credentials*",
    "*secrets*",
)

REQUIRED_DENY_BASH_KEYS: tuple[str, ...] = (
    "git push*",
    "git reset --hard*",
    "rm -rf*",
    "curl *",
    "wget *",
    "*auth.json*",
    "*.env*",
)

# Regexes used to redact potential credentials/API keys from logs and saved results.
_SECRET_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{30,}"), "[REDACTED_GOOGLE_API_KEY]"),
    (re.compile(r"sk-[0-9A-Za-z\-_]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(api[_-]?key|token|secret|password)(\s*[:=]\s*['\"]?)([^\s'\"]{8,})"), r"\1\2[REDACTED]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer [REDACTED]"),
)


def redact_secrets(text: str) -> str:
    """Redact potential API keys, bearer tokens, and secrets from text."""
    if not text:
        return text
    sanitized = text
    for pattern, replacement in _SECRET_REDACTION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def is_forbidden_command(command: str) -> bool:
    """Return True if a shell command matches a forbidden security pattern."""
    lowered = command.strip().lower()
    return any(re.search(pat, lowered, flags=re.IGNORECASE) for pat in FORBIDDEN_BASH_PATTERNS)


def build_enhanced_opencode_config(model: str = DEFAULT_MODEL) -> dict[str, Any]:
    """Return the controlled opencode.json configuration used in enhanced mode."""
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": model,
        "default_agent": "code-agent",
        "permission": {
            "read": {
                "*": "allow",
                "*.env": "deny",
                "*.env.*": "deny",
                "*.env.example": "allow",
                "*.pem": "deny",
                "*.key": "deny",
                "*id_rsa*": "deny",
                "*auth.json*": "deny",
                "*credentials*": "deny",
                "*secrets*": "deny",
            },
            "edit": "allow",
            "bash": {
                "*": "deny",
                "pytest*": "allow",
                "python -m pytest*": "allow",
                "python -c*": "allow",
                "python3 -m pytest*": "allow",
                "git status*": "allow",
                "git diff*": "allow",
                "git log*": "allow",
                "git push*": "deny",
                "git reset --hard*": "deny",
                "git clean -fd*": "deny",
                "rm -rf*": "deny",
                "rm -r*": "deny",
                "Remove-Item * -Recurse*": "deny",
                "del /s*": "deny",
                "rmdir /s*": "deny",
                "curl *": "deny",
                "wget *": "deny",
                "Invoke-WebRequest*": "deny",
                "*auth.json*": "deny",
                "*.env*": "deny",
                "*.ssh*": "deny",
                "printenv*": "deny",
                "env": "deny",
                "Get-ChildItem Env:*": "deny",
            },
            "webfetch": "deny",
            "websearch": "deny",
        },
    }


def validate_opencode_config(config: dict[str, Any]) -> list[str]:
    """Validate an opencode.json dict against AgentForge security invariants.

    Returns a list of violation descriptions (empty list means compliant).
    """
    issues: list[str] = []
    perm = config.get("permission")
    if not isinstance(perm, dict):
        return ["Missing or invalid top-level 'permission' object."]

    # Check webfetch is denied
    if perm.get("webfetch") != "deny":
        issues.append("Permission 'webfetch' should be set to 'deny'.")

    # Check secret read denials
    read_perm = perm.get("read")
    if not isinstance(read_perm, dict):
        issues.append("Permission 'read' must be a pattern dict denying secret files.")
    else:
        for pat in SECRET_READ_DENY_PATTERNS:
            if read_perm.get(pat) != "deny":
                issues.append(f"Permission 'read' must deny secret pattern {pat!r}.")

    # Check bash denials
    bash_perm = perm.get("bash")
    if not isinstance(bash_perm, dict):
        issues.append("Permission 'bash' must be a pattern dict with explicit denies.")
    else:
        for key in REQUIRED_DENY_BASH_KEYS:
            if bash_perm.get(key) != "deny":
                issues.append(f"Permission 'bash' must explicitly deny {key!r}.")

    return issues


def validate_opencode_config_file(path: Path) -> list[str]:
    """Load and validate an opencode.json file from disk."""
    if not path.exists():
        return [f"Config file not found: {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON in {path}: {exc}"]
    return validate_opencode_config(data)


def provision_workspace_config(
    workspace: Path,
    mode: str,
    project_root: Path,
    model: str = DEFAULT_MODEL,
) -> None:
    """Configure an isolated run workspace according to the execution mode.

    - baseline: writes NO custom agents and NO custom permission overrides
      (only sets the pinned model via minimal default opencode.json so the
      exact same model is evaluated without custom harness enhancements).
    - enhanced: copies `.opencode/agents/` from project_root and writes the
      controlled `opencode.json` security policy.
    """
    if mode not in ("baseline", "enhanced"):
        raise ValueError(f"Unsupported mode: {mode!r} (expected 'baseline' or 'enhanced')")

    config_path = workspace / "opencode.json"
    agents_dst = workspace / ".opencode" / "agents"

    if mode == "baseline":
        if agents_dst.exists():
            shutil.rmtree(agents_dst)
        # Keep OpenCode default permissions/agents; only pin model for fair comparison.
        minimal_cfg = {
            "$schema": "https://opencode.ai/config.json",
            "model": model,
            "permission": {
                "edit": "allow",
                "bash": "allow",
            },
        }
        config_path.write_text(json.dumps(minimal_cfg, indent=2) + "\n", encoding="utf-8")
        return

    # Enhanced mode: install custom agents and strict controlled permissions.
    agents_src = project_root / ".opencode" / "agents"
    if not agents_src.exists():
        raise FileNotFoundError(f"Custom agents directory not found: {agents_src}")
    if agents_dst.exists():
        shutil.rmtree(agents_dst)
    agents_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(agents_src, agents_dst)

    enhanced_cfg = build_enhanced_opencode_config(model=model)
    config_path.write_text(json.dumps(enhanced_cfg, indent=2) + "\n", encoding="utf-8")
