---
status: review
owner: claude
reviewer: user
---

# Git interface, build missions and workflow tools

## Goal

Mission Control gets a Git interface. Each repo shows its status, a diff viewer, staging and commits, history, branches, worktrees, push, pull and GitHub links. "Build" missions run each agent in its own Git worktree, so the user can compare the diffs, then merge, push or open a pull request, or discard.

The task also adds:
- A synthesizer step that merges the agents' answers.
- A Run button on board cards.
- A budget guard and a usage-over-time chart.
- An Images screen that uses Antigravity's image generator. It runs on the user's Google AI Pro sign-in, with no API key.

## Scope

- Project folder: this vault (`Agent Workspace`)
- Files: `mission_control/*`, `mission_photos.py`
- Repos are only changed through explicit user actions in the app. Build missions write to separate worktrees and branches named `mc/...`.
- Out of scope for now: GitHub Copilot CLI as a 5th agent, which needs an install the user approves. The Qwen integration is dropped at the user's request.

## Handoff

- Changes made (2026-12-12):
  - New `mission_control/gitops.py` (repos, status, diffs, stage, commit, branches, push/pull, worktrees, merge, PR/issue links).
  - New `mission_control/images.py` (Nano Banana through Antigravity, gallery in `Images/`).
  - New `mission_control/quota.py` (plan limits from `agy usage`, Codex session logs, and Claude rate-limit events).
  - New `web/features.js` (Git, Images and Usage screens; build/synthesis UI).
  - Changed `core.py`, `server.py`, `vault.py`, `web/*`, `mission_photos.py`.
  - Build missions give each agent its own `mc/<run>-<agent>` worktree, with build-specific assignments. Mission Control commits each agent's changes. Merge, PR and discard each need the user's click.
  - Antigravity in build mode gets only read-only shell commands (list/read/search, `git status/diff/log`). Anything else is refused, and the lane explains why.
  - A lane that stops early but has edits is marked **Partial**, and its branch is kept.
- Verification and results (test vault and demo repo in a temp folder):
  - Git screen: status, file diff, stage + commit, branches, compare, and merge all work.
  - Build run with all 3 agents: Codex Done (+7 −2, 59 s; it no longer hangs after the sandbox fix), Claude Done (+7 −1). Antigravity's rerun was Done (+32), and its 5 new tests pass.
  - Compare-diffs view: OK. The synthesizer produces Recommendation, Agreement and Disagreement sections in an Advise run.
  - Board Run: the card moved In progress → Review, and the run was logged in the task note.
  - Usage screen: plan limits, tiles, chart + tooltip, and the By-model table all work.
  - Images: one 16:9 image in about 30 s. A duplicate log copy was found and fixed.
  - Not tested: push, PR and issue against a real GitHub remote (the demo repo has no remote).
- GitHub Copilot as a 5th agent (2026-12-12, with the user's OK):
  - Installed `@github/copilot` 1.0.125 with npm. Mission Control runs its native `copilot.exe` (VS Code's `copilot-shim` is only a launcher).
  - Mode: non-interactive, JSON output, usage file. Advise runs deny file writes and shell. Build runs allow file writes and read-only commands; git commit/push/checkout/reset are denied.
  - Also added: connectors (`--additional-mcp-config`), photos (`--attachment`), models (Auto plus models seen in earlier runs), reasoning effort, chart color `#c2549d` (validated for dark and light), and Copilot connectors in the Connectors list.
  - Verified: it is detected, shows a lane and toggle, and an unsigned run shows "Unavailable" with sign-in steps.
  - Verified after the user signed in:
    - The prompt arrives over stdin.
    - Events: `assistant.message_delta`/`assistant.message`, `tool.execution_start/complete`, `session.auto_mode_resolved`. Usage comes from the usage file's `modelMetrics` (`inputTokens` includes cache reads and writes).
    - Advise run: Done; Auto picked gpt-6-luna; 15k tokens, 0.09 AI credits.
    - Build run: Done, +6 −1 on `mc/…-copilot`. It used glob, view, rg, `git status`/`git diff` and apply_patch; the median fix is correct; the only commit is Mission Control's.
    - A refused command (`python -c`) doesn't end Copilot's turn: it reports the refusal and finishes.
    - The Usage chart and By-model table show Copilot.
  - Also fixed: zero-usage rows from agents that never ran are no longer listed in Usage.
- 2026-12-12, Claude Code: added the **Projects** screen, so each project starts the next mission from the right point.
  - New `mission_control/projects.py` and `web/projects.js`: one note per project in `Projects/` (summary, current state, next step, notes, mission log). `gitops.summary()` gives a project's branch, uncommitted files, ahead/behind, last commit and `mc/` branches waiting for review.
  - The project page shows "Pick up where you left off": the editable next step, the last mission's outcome (the synthesis recommendation, else the first agent's answer), the repository state and the open tasks with Run. **Continue** fills the mission with the next step, the project's repository (Build mode) and its agents. The composer has a Project picker.
  - Missions started from a project send its brief to every agent (shown in **What agents get**). The report gets `project:` frontmatter and a link, and a line goes into the note's `## Mission log`. Tasks made from a project carry `project:`, and running one brings the brief and uses the project's repository.
  - Fixed: frontmatter values that were JSON-quoted (Windows paths such as `repo:`) were read back with doubled backslashes.
  - `Projects/` is in `.gitignore`, like `Missions/`, because the GitHub repo is public.
  - Verified in a scratch vault with a demo repo: created a project, Continue set build mode + repo + Claude, a Haiku build run finished Done on `mc/…-claude` ($0.02), and the report and mission log were linked to the project. A project task Run carried the project, moved the task to review and was logged. The Settings dialog, status change, brief dialog and outcome excerpt all checked out, with no console errors. The test server, vault and repo were removed afterwards.
- 2026-12-12, Claude Code: added the **Profile** screen at the bottom of the sidebar (button with initials and a gear).
  - New `mission_control/settings.py` and `web/profile.js`, with tabs for Settings, Connections and Models. Settings live in `.mission-control/settings.json` (git-ignored).
  - Settings: display name; theme; what new missions start with (agents, model and effort per agent, synthesizer, budget, time limit), sharing the Mission screen's choices; the vault path.
  - Connections:
    - Agent sign-in status comes from `codex login status`, `claude auth status --json`, `agy usage` and Copilot's `~/.copilot/config.json` (`lastLoggedInUser`). No tokens are read.
    - **Sign in** / **Switch account** opens a PowerShell window running the CLI's own login.
    - Also shown: Git version, identity and credential helper, whether GitHub CLI is installed, and the MCP connector count.
  - Models: each agent's CLI list, plus custom models (id checked: no spaces, can't start with `-`) merged into `agent_inventory`, and "Use for new missions". The run API now rejects a model or effort starting with `-`.
  - Verified in the browser:
    - all four agents read as signed in with the right accounts;
    - adding `claude-sonnet-5-5[1m]` showed it in the Mission lane's menu, and it could be selected and removed;
    - a bad id and a duplicate were refused;
    - name and avatar updated, light and dark both checked, no console errors.
  - The Sign in button was not clicked in testing, since it opens a terminal on the desktop. Test values were removed afterwards.
- Open questions or blockers: GitHub CLI (`gh`) is not installed, so pull requests open on github.com. Copilot's Auto offered only gpt-6-luna on this account.
- Next action and who takes it: the user restarts Mission Control, creates a project for a real repo and reviews it.

## Review

