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

## Project context

Add a repo path, project summary, or standing constraints here when you start a project. Store credentials in the provider’s own sign-in or credential manager.
