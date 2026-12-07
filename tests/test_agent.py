"""Verify PySDK agent attribution for representative CLI detector cases."""

import pytest
from nebius.base._agent import detect_agent, detect_agent_host


@pytest.mark.parametrize(
    ("env", "want"),
    [
        ({"AI_AGENT": " Custom-Agent@2.0 ", "AGENT": "goose", "CODEX_THREAD_ID": "thread"}, "custom-agent/2.0"),
        ({"AI_AGENT": "a" * 65, "CODEX_THREAD_ID": "thread"}, "codex"),
        ({"AI_AGENT": "bad;agent\r\nheader"}, ""),
        ({"AI_AGENT": "TRUE", "CODEX_THREAD_ID": "thread"}, "codex"),
        ({"AGENT": "yes", "VIBE_SESSION": "off"}, "unknown"),
        ({"VIBE_SESSION": "0", "CLAUDECODE": "1"}, ""),
        ({"VIBE_SESSION": "1"}, "mistral-vibe"),
        ({"OPENCLAW_SHELL": "exec"}, "openclaw"),
        ({"OPENCLAW_SHELL": "tui-local", "OPENCLAW_CLI": "1"}, ""),
        ({"OPENCLAW_SHELL": "acp-client", "OPENCLAW_CLI": "1"}, ""),
        ({"OPENCLAW_SHELL": " ACP-Client ", "OPENCLAW_CLI": "1"}, ""),
        ({"GROK_PLUGIN_DATA": "/tmp/plugin-data", "CLAUDE_CODE": "1"}, "grok"),
        ({"GROK_AGENT": "1", "CODEX_THREAD_ID": "thread"}, "codex"),
        ({"GROK_AGENT": "1", "GEMINI_CLI": "1"}, "gemini"),
        ({"GROK_AGENT": "1"}, "grok"),
        ({"GROK_AGENT": "reviewer"}, ""),
        ({"ROO_ACTIVE": "true", "CLINE_ACTIVE": "true"}, "roo-code"),
        ({"ROO_ACTIVE": "0", "CLINE_ACTIVE": "true"}, "cline"),
    ],
)
def test_detect_agent(env: dict[str, str], want: str) -> None:
    assert detect_agent(env) == want


@pytest.mark.parametrize(
    ("env", "want"),
    [
        (
            {
                "T3CODE_THREAD_ID": "thread",
                "CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "Codex Desktop",
                "CODEX_THREAD_ID": "native",
            },
            "t3-code",
        ),
        ({"CLAUDE_CODE_ENTRYPOINT": "t3-code"}, "t3-code"),
        ({"OPENCLAW_SHELL": "acp-client"}, "openclaw"),
        ({"OPENCLAW_SHELL": " ACP-Client "}, "openclaw"),
        ({"OPENCLAW_SHELL": "tui-local"}, ""),
        ({"AI_AGENT": "github_copilot_app_agent", "COPILOT_AGENT": "1"}, "github-copilot-app"),
        ({"AI_AGENT": " GitHub_Copilot_App_Agent "}, "github-copilot-app"),
        ({"AI_AGENT": "github_copilot_vscode_agent"}, "vscode"),
        ({"COPILOT_AGENT": "1"}, "vscode"),
        ({"COPILOT_AGENT": " TRUE "}, "vscode"),
        ({"COPILOT_AGENT": " OFF "}, ""),
        ({"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}, "claude-desktop"),
        ({"CLAUDE_CODE_ENTRYPOINT": "claude-code-github-action"}, "github-actions"),
        ({"CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "Codex Desktop", "CODEX_THREAD_ID": "thread"}, "codex-desktop"),
        ({"CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "Codex Desktop"}, ""),
        ({"CODEX_INTERNAL_ORIGINATOR_OVERRIDE": "codex_vscode", "CODEX_THREAD_ID": "thread"}, ""),
        ({"OZ_RUN_ID": "run", "CODEX_THREAD_ID": "thread"}, "warp-oz"),
        ({"CI": "true", "GITHUB_ACTIONS": "true", "TERM_PROGRAM": "vscode"}, ""),
        ({"CLAUDE_CODE_ENTRYPOINT": "sdk-ts"}, ""),
        ({"T3CODE_THREAD_ID": "", "OZ_RUN_ID": ""}, ""),
        ({"T3CODE_HOME": "/tmp/t3"}, ""),
    ],
)
def test_detect_agent_host(env: dict[str, str], want: str) -> None:
    assert detect_agent_host(env) == want
