---
status: review
owner: claude
reviewer: unassigned
---

# Connectors in missions and token usage

## Goal

Mission Control can give agents chosen MCP connectors during a mission. It also shows token usage (in, out, cached, and cost where reported) for each agent and for the whole run, in the live lanes and in the saved report. The user can choose the model for each agent, plus the reasoning effort for Codex. The user asked for model selection while this task was in progress.

## Scope

- Project folder: this vault (`Agent Workspace`)
- Files: `mission_control/core.py`, `mission_control/connectors.py`, `mission_control/server.py`, `mission_control/vault.py`, `mission_control/web/*`, `mission_photos.py`
- Depends on the Mission Control desktop app (built 2026-12-11)

## Handoff

- **Changes made**
  - **Connector picker in the composer.** The chosen MCP servers are passed to every agent in the mission:
    - Claude Code: `--mcp-config` with `--strict-mcp-config`, `--permission-mode dontAsk`, and `--allowedTools mcp__<name>`. Built-in tools are off (`--tools ""`).
    - Codex: `-c mcp_servers={...}`, read-only sandbox.
    - Antigravity: ACP `session/new` with `mcpServers`, in "default" mode. Mission Control approves only `call_mcp_tool` requests for the chosen servers and refuses everything else.
    - With no connectors chosen, agents run without tools. Codex now gets `mcp_servers={}`, so its own configured servers no longer load in missions.
  - **Token usage per agent, from each CLI's own output:**
    - Claude: the `result` event, including dollar cost.
    - Codex: `--json` `turn.completed`.
    - Antigravity: `result.usage` (headless) or the ACP prompt `usage`.
    - Lanes show tokens in, tokens out and cost, with a tooltip for cached and reasoning tokens. The run bar shows the total.
    - Reports get a Usage table, plus `tokens_total`, `cost_usd` and `connectors` in the frontmatter. History lists tokens for each mission.
  - **Model picker on each lane, and an effort picker for Codex:**
    - Codex models come from `~/.codex/models_cache.json`, with the default from `config.toml`.
    - Antigravity models come from `agy models`.
    - Claude offers aliases and model IDs.
  - **Live streaming:** Antigravity now streams text (`text_delta`). Codex activity shows reasoning, commands and connector calls.
- **Verification and results**
  - Tested in a scratch copy of the vault with a stub MCP server:
    - All three agents called the stub's `echo` tool and returned `STUB-ECHO: mission-control`.
    - Claude ran on Haiku, Antigravity on `gemini-4-neon-low`, and Codex at low effort.
    - Usage was reported for all three, and the report table rendered.
  - The no-connector run passed for all three agents, with live streaming.
  - The real vault was not changed by the tests: no `.mcp.json` was added and no new reports were written.
- **Open questions or blockers**
  - Claude Code shows cost. Codex and Antigravity report tokens only, so the app shows no cost for them.
  - Antigravity's headless "plan" mode sometimes writes a plan artifact instead of answering directly. This already happened before this task.
- **Next action and who takes it:** the user tries a mission in the app (close and reopen the window to load the new version). If wanted, the user names a reviewer.

## Review

