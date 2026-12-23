---
status: review
owner: claude
reviewer: user
---

# One editor per connected app

## Goal

All models can work on the same live app, for any app, without overwriting each other. The boss is the editor: it receives research, models and code from the others and decides where and how to integrate them.

## Scope

`mission_control/connectors.py`, `team.py`, `core.py`, `projects.py`, `server.py`, `mission_photos.py`, `web/team.js`, `web/projects.js`, `web/app.css`.

## Handoff

- Access: each connector has an editor (the boss, an agent, everyone in turn, or nobody) and "Others may look". Look-only tools are the ones the MCP server marks with `readOnlyHint`. When a server marks none or can't be asked, only the editor gets in and the plan says so. The tool list is remembered for a week.
- Enforcement: Claude Code by allowed tools, Codex by `enabled_tools`, Copilot by the tool list in its connector config, Antigravity by refusing the call. A helper never gets more than the job it helps.
- Order: lookers may work at the same time; while one job edits, no other job uses that connector.
- The boss plans an integration job for itself and runs it with the model chosen as the boss.
- A project stores this as one line in its note: `connectors: "Name (boss edits, others look)"`. Advanced missions from a project follow it too; there the boss doesn't exist, so everyone only looks.
- Fixed on the way: Codex refused every editing tool of a connector, even when allowed.
- Verified: all four real agents could use a look-only tool and not the editing one; all four can edit as the editor. A real mission on a stand-in app: Codex and Antigravity looked and delivered files, and Claude as the boss made the only change.
- Not verified: a full mission in a real Roblox Studio or Blender session.
- Next action and who takes it: the user opens the game in Studio and tries a small mission.

## Review
