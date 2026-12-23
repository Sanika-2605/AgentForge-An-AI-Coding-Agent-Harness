"""AgentForge — AI Coding Agent Harness around OpenCode and Google Gemini."""

__version__ = "1.0.0"

DEFAULT_MODEL = "google/gemini-3-flash-preview"
DEFAULT_TIMEOUT_SECONDS = 180
DEFAULT_MAX_RETRIES = 3

# Official pricing (USD per 1M tokens) verified via `opencode models google --verbose`
# on OpenCode 1.19.6 for google/gemini-3-flash-preview.
VERIFIED_MODEL_PRICING_PER_1M: dict[str, dict[str, float]] = {
    "google/gemini-3-flash-preview": {
        "input": 0.50,
        "output": 3.00,
        "cache_read": 0.05,
        "cache_write": 0.00,
    }
}
