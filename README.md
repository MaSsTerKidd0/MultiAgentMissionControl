# Multi-Agent Mission Control

A Windows desktop app that sends one mission to several coding agents at once — **Codex**, **Claude Code**,
**Antigravity** and **GitHub Copilot** — streams their answers side by side, and saves a report to an
Obsidian vault.

## Features

- **Projects** — one note per project (summary, current state, next step, mission log). **Continue** starts the next
  mission from where the last one left off, with the project's brief, repository and agents.
- **Boss missions** — pick one model as the boss. It plans the mission, hands jobs to the other agents and Nano Banana
  (with the connectors, web access and skills you allow), checks their work, and reports back.
- **Talk to the boss** — write to it while the team works, after the mission, or days later from History. It answers or gives
  the team new jobs that build on the existing files.
- **Results** — finished files, what was created or changed, and the steps made in a connected app, opened in tabs at the side.
- **Missions** — each agent works the same goal from its own angle; an optional synthesizer merges the answers.
- **Build missions** — each agent edits its own Git worktree (`mc/<run>-<agent>` branch). You compare the diffs,
  then merge, open a pull request, or discard. Agents never commit, push or merge.
- **Git** — status, diffs, staging, commits, history, branches, pull/push and GitHub links for your repositories.
- **Board** — task notes as a Kanban board; run a task with its owner agent.
- **Connectors** — pick MCP servers per mission.
- **Images** — Nano Banana image generation through Antigravity.
- **Profile** — settings, each agent's sign-in status (with a Sign in button that opens the CLI's own login), Git and
  connector status, and custom models per agent.
- **Skills** — every SKILL.md on the PC in one searchable list, whichever agent or project it was made for. For each job the
  worker sees a short list of fitting skills and opens only what it needs.
- **Updates** — the installed app tells you about a new version and updates itself when you click.
- **Usage** — tokens and cost per mission, plus each plan's 5-hour and weekly limits.

## Install

Download the Windows installer from [Releases](https://github.com/MaSsTerKidd0/MultiAgentMissionControl/releases) and follow the
**[guide](GUIDE.md)**: it covers signing in to your own agents and the first mission. No accounts or keys are included.

## Requirements

- Windows, Git, Microsoft Edge (for the app window); Python 3.12 and Pillow when you run from source
- Any of the agent CLIs, each signed in with its own login: `codex`, `claude`, `agy`, `copilot`
  (`npm install -g @github/copilot`, then `copilot login`)

## Run

```powershell
python "Mission Control.pyw"
```

`python mission_control/install_shortcut.py` adds a Desktop shortcut.

`python packaging/build.py` builds the installer. Pushing a `v*` tag builds and publishes it on GitHub
(`.github/workflows/release.yml`), with the notes from `docs/releases/`.

## Secrets

No API keys are needed: the agents use their own CLI sign-ins. If you want to use API keys instead, copy
`.env.example` to `.env` and fill it in. `.env`, `.mcp.json`, generated reports (`Missions/`, `Images/`) and
runtime state (`.mission-control/`) are git-ignored. Never commit keys.

## Vault layout

`Start Here.md` explains the workspace. `Memory.md` holds shared decisions, `Projects/` one note per project, `Tasks/` one note per assignment
(from `Templates/Task.md`), and `Skills/` reusable procedures.

## License

[MIT](LICENSE). The agents and other apps it works with have their own terms.
