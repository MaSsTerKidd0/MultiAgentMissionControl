# Multi-Agent Mission Control

A Windows desktop app that sends one mission to several coding agents at once — **Codex**, **Claude Code**,
**Antigravity** and **GitHub Copilot** — streams their answers side by side, and saves a report to an
Obsidian vault.

## Features

- **Missions** — each agent works the same goal from its own angle; an optional synthesizer merges the answers.
- **Build missions** — each agent edits its own Git worktree (`mc/<run>-<agent>` branch). You compare the diffs,
  then merge, open a pull request, or discard. Agents never commit, push or merge.
- **Git** — status, diffs, staging, commits, history, branches, pull/push and GitHub links for your repositories.
- **Board** — task notes as a Kanban board; run a task with its owner agent.
- **Connectors** — pick MCP servers per mission.
- **Images** — Nano Banana image generation through Antigravity.
- **Usage** — tokens and cost per mission, plus each plan's 5-hour and weekly limits.

## Requirements

- Windows, Python 3.11+, Git, Microsoft Edge (for the app window)
- Any of the agent CLIs, each signed in with its own login: `codex`, `claude`, `agy`, `copilot`
  (`npm install -g @github/copilot`, then `copilot login`)

## Run

```powershell
python "Mission Control.pyw"
```

`python mission_control/install_shortcut.py` adds a Desktop shortcut.

## Secrets

No API keys are needed: the agents use their own CLI sign-ins. If you want to use API keys instead, copy
`.env.example` to `.env` and fill it in. `.env`, `.mcp.json`, generated reports (`Missions/`, `Images/`) and
runtime state (`.mission-control/`) are git-ignored. Never commit keys.

## Vault layout

`Start Here.md` explains the workspace. `Memory.md` holds shared decisions, `Tasks/` one note per assignment
(from `Templates/Task.md`), and `Skills/` reusable procedures.
