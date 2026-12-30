# Shared memory

Read this at the start of a task. Add confirmed preferences, decisions, and project facts that another agent will need later. Link to the task where the information came from when there is one.

## Working preferences

- Use Obsidian as the shared workspace for Codex, Claude Code, and Antigravity.
- Keep assignments separate and save useful workflows as reusable skills.

## Decisions

- Task notes hold progress, evidence, and handoffs. This note holds context that applies across tasks.
- Each task has one owner at a time. Separate work can run in parallel when each task has its own files or Git worktree.
- Mission Control missions run agents without tools by default. Only the MCP connectors picked for a mission are given to all agents. Built-in file edits and shell commands stay off. See [[Tasks/001-connectors-in-missions-and-token-usage]].
- Build missions edit code only in a per-agent Git worktree (`mc/<run>-<agent>` branches under `.mission-control/worktrees/`). The user reviews each branch and merges it, opens a PR, or discards it. Agents never commit, push or merge themselves. See [[Tasks/002-git-interface-and-build-missions]].
- Image generation uses Antigravity's built-in Nano Banana tool on the user's Google AI Pro sign-in, with no API key. Qwen is not used.
- GitHub Copilot CLI (npm `@github/copilot`) is Mission Control's 5th agent (2026-12-12). It signs in with `copilot login`, a GitHub browser flow the user does themself. Like Antigravity, it may only edit files and run read-only commands in build missions.
- Projects live as notes in `Projects/` (2026-12-12). A mission started from a project gets the project's brief (summary, state, next step, notes, last 3 outcomes, repo state, open tasks), and its report is tagged `project:` and logged in the note. `Projects/` stays out of the public GitHub repo, like `Missions/`.
- The Profile screen (2026-12-12) only asks each CLI whether it's signed in (`codex login status`, `claude auth status`, `agy usage`, Copilot's config). It never reads tokens. Sign in opens the CLI's own login for the user to finish. Custom models live in `.mission-control/settings.json` and are added to the CLI's own list.
- Boss missions (2026-12-23): one model leads, the others get jobs. The boss itself has no tools; Mission Control checks its plan and enforces who may use each connector. Connectors are off until the user turns them on, and the plan waits for the user's OK by default. See [[Tasks/003-boss-missions]].
- Claude Code runs with `acceptEdits` in Build and Boss missions, which keeps its reads and edits inside the mission folder (2026-12-23). Allowing `Write` by name let it write anywhere.
- One editor per connected app (2026-12-23, the user's decision): by default the boss edits and the others may only look. They hand in research, models and code; the boss decides what goes in and where. It is general for every connector, enforced by tool name in each agent's CLI, and saved per project. See [[Tasks/006-one-editor-per-app]].
- Updates (2026-12-24, the user's plan): the installed app never updates by itself, always by a click, and pre-releases count. A source copy only shows that there is a newer version and never runs `git pull`. Each version has its own `app-<version>` folder, so a broken update leaves the old one working. See [[Tasks/008-update-button]].
- Skills rule (2026-12-23, the user's decision): every job, each worker looks at a short list of fitting skills and picks its own, to save tokens and time. Never paste whole skills or the full list into a prompt. See [[Tasks/004-skills-tab-and-helpers]].
- Who edits an app (2026-12-30, the user's decision): one editor stays the default. For an app the user can choose “Whoever makes it puts it in”: several workers edit in turn, the boss checks the app after each change with look-only tools, and a failed check stops further changes for that round. After a round that changed an app the mission waits for the user's review. See [[Tasks/012-writers-edit-review-and-browser]].
- Team browser (2026-12-30, the user's idea): a hidden Edge with an empty profile that the user can watch. Only public web addresses, no sign-ins, never passwords or card numbers. It doesn't search and doesn't work around bot checks; workers use their own web search. See [[Tasks/012-writers-edit-review-and-browser]].
- Plan limits (2026-12-26, the user's idea): the boss sees how much of each plan is left, and a worker under the user's floor (10% unless changed) gets no new jobs. The numbers come from each CLI's own free status question, never from a token or a paid message. See [[Tasks/011-plan-limits-for-the-boss]].
- Releases (2026-12-23): `packaging/build.py` builds from Git-tracked files only and stops if it finds a key, a private file or a path of the PC. Pushing a `v*` tag makes GitHub build and publish it. The version is in `mission_control/__init__.py`, the notes in `docs/releases/`. Everyone signs in with their own accounts; nothing private is ever shipped. See [[Tasks/005-release-0.0.1]].

## Project context

Add a repo path, project summary, or standing constraints here when you start a project. Store credentials in the provider’s own sign-in or credential manager.

