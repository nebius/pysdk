"""Identify the agent and its host from child-process environment markers."""

import re
from collections.abc import Mapping

_SLUG = re.compile(r"[a-z0-9._-]+(@[a-z0-9._-]+)?(/[a-z0-9._-]+)*")
_MAX_SLUG_LENGTH = 64
_CLAUDE_VERSION_SLUG = re.compile(r"claude-code_([0-9]+-[0-9]+-[0-9]+)_agent")
_COPILOT_SLUGS = {
    "github_copilot_cli",
    "github_copilot_cli_agent",
    "github_copilot_vscode",
    "github_copilot_vscode_agent",
    "github_copilot_cloud",
    "github_copilot_cloud_agent",
    "github_copilot_app_agent",
}
_TRUE = {"1", "t", "true", "y", "yes", "on"}
_DISABLED = {"", "0", "f", "false", "n", "no", "off"}


def _enabled(value: str) -> bool:
    return value.strip().lower() not in _DISABLED


def _agent_slug(value: str) -> str:
    agent = value.strip().lower()
    if not _SLUG.fullmatch(agent):
        return ""
    if agent in _COPILOT_SLUGS:
        return "github-copilot"
    if version := _CLAUDE_VERSION_SLUG.fullmatch(agent):
        agent = "claude-code/" + version[1].replace("-", ".")
    agent = agent.removesuffix("/agent")
    if len(agent) > _MAX_SLUG_LENGTH or not _SLUG.fullmatch(agent):
        return ""
    return agent.replace("@", "/", 1)


def detect_agent(env: Mapping[str, str]) -> str:
    """Return a User-Agent slug or an empty string."""

    # Keep these rules in sync with api/tools/cli/internal/aidetect.
    def present(*names: str) -> bool:
        return any(env.get(name) for name in names)

    def enabled(*names: str) -> bool:
        return any(_enabled(env.get(name, "")) for name in names)

    fallback = ""
    for name in ("AI_AGENT", "AGENT"):
        agent = _agent_slug(env.get(name, ""))
        if agent in _DISABLED:
            continue
        if agent not in _TRUE:
            return agent
        fallback = "unknown"

    openclaw_shell = env.get("OPENCLAW_SHELL", "").strip().lower()
    markers = (
        ("openclaw", openclaw_shell not in {"tui-local", "acp-client"} and enabled("OPENCLAW_CLI", "OPENCLAW_SHELL")),
        ("qwen-code", enabled("QWEN_CODE")),
        ("deepseek-harness", enabled("DSH_SHELL") or present("DSH_SESSION_ID", "DSH_SESSION_JSONL")),
        ("kilo", enabled("KILO")),
        ("amp", present("AMP_CURRENT_THREAD_ID")),
        ("github-copilot", enabled("COPILOT_CLI", "COPILOT_AGENT") or present("COPILOT_AGENT_SESSION_ID")),
        ("kiro", present("AGENT_DISPLAY_OUT") and present("AGENT_CONTEXT_OUT")),
        ("mistral-vibe", enabled("VIBE_SESSION")),
        ("firebender", enabled("FIREBENDER_TERMINAL")),
        ("hermes-agent", enabled("HERMES_AGENT") or present("HERMES_SESSION_ID")),
        ("kimi", present("KIMI_PLUGIN_ROOT")),
        ("grok", present("GROK_PLUGIN_ROOT", "GROK_PLUGIN_DATA")),
        ("claude-cowork", enabled("CLAUDE_CODE_IS_COWORK")),
        ("claude-code", enabled("CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE") or present("CLAUDE_CODE_SESSION_ID")),
        (
            "codex",
            enabled("CODEX_CI", "CODEX_SANDBOX_NETWORK_DISABLED")
            or present("CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_TOOL_CALL_ID", "CODEX_SANDBOX"),
        ),
        ("gemini", enabled("GEMINI_CLI")),
        ("grok", env.get("GROK_AGENT") == "1"),
        ("pi", enabled("PI_CODING_AGENT") or present("PI_SESSION_ID")),
        ("crush", enabled("CRUSH")),
        ("goose", enabled("GOOSE_TERMINAL")),
        ("opencode", enabled("OPENCODE")),
        ("cursor", enabled("CURSOR_AGENT") or env.get("CURSOR_EXTENSION_HOST_ROLE") == "agent-exec"),
        ("roo-code", enabled("ROO_ACTIVE", "ROO_CLI_RUNTIME")),
        ("cline", enabled("CLINE_ACTIVE") or present("CLINE_WRAPPER_PATH")),
        ("augment-cli", enabled("AUGMENT_AGENT")),
        ("antigravity", enabled("ANTIGRAVITY_AGENT")),
        ("trae", present("TRAE_AI_SHELL_ID")),
        ("warp", present("OZ_RUN_ID")),
    )
    for agent, matched in markers:
        if matched:
            return agent
    return fallback


def detect_agent_host(env: Mapping[str, str]) -> str:
    """Return a host slug or an empty string."""
    claude_entrypoint = env.get("CLAUDE_CODE_ENTRYPOINT")
    explicit_agent = env.get("AI_AGENT", "").strip().lower()
    markers = (
        ("t3-code", env.get("T3CODE_THREAD_ID") or claude_entrypoint == "t3-code"),
        ("openclaw", env.get("OPENCLAW_SHELL", "").strip().lower() == "acp-client"),
        ("github-copilot-app", explicit_agent == "github_copilot_app_agent"),
        ("vscode", explicit_agent == "github_copilot_vscode_agent" or _enabled(env.get("COPILOT_AGENT", ""))),
        ("claude-desktop", claude_entrypoint == "claude-desktop"),
        ("github-actions", claude_entrypoint == "claude-code-github-action"),
        (
            "codex-desktop",
            env.get("CODEX_INTERNAL_ORIGINATOR_OVERRIDE") == "Codex Desktop"
            and (env.get("CODEX_THREAD_ID") or env.get("CODEX_SESSION_ID") or env.get("CODEX_TOOL_CALL_ID")),
        ),
        ("warp-oz", env.get("OZ_RUN_ID")),
    )
    for host, matched in markers:
        if matched:
            return host
    return ""
