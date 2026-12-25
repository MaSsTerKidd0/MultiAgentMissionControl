---
status: review
owner: claude
reviewer: user
---

# Release 0.0.3

## Goal

Publish the fixes found in the first real boss mission (a bow and arrow game in Roblox Studio, 2026-12-25).

## Scope

`mission_photos.py`, `mission_control/connectors.py`, `team.py`, `web/app.js`, `docs/releases/v0.0.3.md`.

## Handoff

- `is_read_only_command` is an allow-list: text in quotes is set aside, `{ }` may only hold properties of the current item and comparisons, and anything not understood is refused. Options that write a file or run a program (`rg --pre`, `git --output`) are refused too.
- After a refusal, Antigravity gets a message in the same session and goes on, up to four times.
- Look-only tools are learned for every connector, so Results lists only possible changes.
- Next: token limits per model for the boss, with the age of each number and a floor set by the user.

## Review
