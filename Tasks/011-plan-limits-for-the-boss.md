---
status: review
owner: claude
reviewer: user
---

# Plan limits for the boss

## Goal

The boss plans with what is left of each model's plan, and stops using a model before it runs dry (the user's idea, 2026-12-25).

## Scope

`mission_control/quota.py`, `team.py`, `server.py`, `web/features.js`, `web/team.js`, `web/app.js`, `web/app.css`, `GUIDE.md`.

## Handoff

- **Where the numbers come from** (all live, no tokens used): Codex `app-server` with `account/rateLimits/read`; `claude -p /usage`; `agy usage`; Copilot's server mode with `account.getQuota`. Before this, Codex's number came from its last session and could be days old, and Claude had no percentage.
- If a CLI doesn't answer, the last good number is kept and marked as older. Unknown means the worker is never stopped.
- An older Claude Code could send `/usage` to the model as a message. The app notices that and never asks that way again until it is restarted.
- Answers are kept for up to 5 minutes for missions, 2 minutes for the screen (15 for Claude, the slow one). A worker's number is asked again after each of its jobs.
- **LOW** is under 25%: the boss is told to give small jobs only, and the worker is told to work lean. **STOPPED** is under the user's floor.
- The floor is enforced by the app, not left to the prompt: in the plan the job moves to another worker, with a note. If nobody else may make the same changes in a connected app, the job stays and is skipped with the reason. The same check runs again when a job starts, and the boss then gets one more round.
- A job that is already running is never cut off. The boss may go under its own floor to check the work and answer, but not to start.
- Floors are per window of the app, like the rest of Team & tools. Missions in Advanced mode don't use them: there the user picks the agents.
- Also fixed: pressing Run before the agents were found made a team of the boss alone.
- Released in 0.0.4 (2026-12-26). The installed build reads all four limits. Moving or skipping a job was tested with stand-in agents only, not in a real mission.

## Review
