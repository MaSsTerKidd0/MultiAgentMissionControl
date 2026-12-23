---
status: review
owner: claude
reviewer: user
---

# Boss missions

## Goal

The user picks one model as the boss and gives it a mission. The boss decides the work, gives jobs to the other models (Gemini researches, Astra models, Nano Banana makes textures) and stays in charge. Workers can use MCP connectors, tools and skills. No per-agent setup needed.

## Scope

`mission_control/team.py`, `skills.py`, `web/team.js`, and small changes in `core.py`, `server.py`, `projects.py`, `vault.py`, `web/app.js`, `web/index.html`, `web/app.css`.

## Handoff

- How it works: the boss replies with a JSON job list. `team.clean_jobs` drops unknown workers and models, connectors a worker may not use, and circular dependencies, and shows what it changed. Jobs run in dependency order, up to 4 at once, never two on one connector. The boss then sees the reports, text files, pictures (up to 4) and connector log, and gives more jobs or a final answer with its own success verdict.
- Skills are read from every agent's skill folder and put into the worker's prompt, so a skill installed for one agent works for all.
- Fixed on the way: in Build missions Claude Code could read and write outside its worktree. It now runs with `acceptEdits`, which blocked both in a test.
- Verified:
  - Fake-agent tests of the engine: plan, change, approve, limits, dependencies, second round, stop, failures, report.
  - Real run, boss Claude Haiku: Nano Banana made textures, Gemini searched the web, Codex wrote a Luau file and called a stub connector. The boss sent a second round to measure the texture seams, and reported honestly that the texture is not seamless.
  - Real run, boss Codex in a Git repo: Claude fixed the code with a skill and a stub connector, on one team branch.
  - Advanced Build mode still works.
- Not verified: a boss mission with the real Roblox Studio or Blender connectors, GitHub Copilot as boss or worker, and Antigravity as boss.
- Next action and who takes it: the user restarts Mission Control, turns on the connectors in Team & tools and tries a real mission.

## Review
