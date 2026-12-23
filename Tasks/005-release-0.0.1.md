---
status: review
owner: claude
reviewer: user
---

# Release 0.0.1

## Goal

A first public version with an installer, release notes and a guide. No secrets inside: every tester signs in with their own accounts.

## Scope

`packaging/`, `docs/releases/`, `GUIDE.md`, `.github/workflows/release.yml`, `mission_control/paths.py`, and small changes in `app.py`, `core.py`, `server.py`, `settings.py` and the Profile and Mission screens.

## Handoff

- Installed app: program in `%LOCALAPPDATA%\Programs\Mission Control`, notes in `Documents\Mission Control`, settings and an optional `.env` in `%LOCALAPPDATA%\MissionControl`. It uses port 47832, so it can run beside a source checkout (47831), which keeps its folders as before.
- Fixed on the way: Codex and Claude Code installed through npm were not found.
- Verified: the leak check catches planted keys, private files and PC paths. The packaged app ran a real Claude mission, and starts empty on a simulated clean PC. The installer installs without admin rights, refuses while the app runs, updates, keeps notes, and uninstalls.
- Not verified: a real second PC. The installer is not signed, so Windows shows a warning.
- To release again: change the version, add `docs/releases/v<version>.md`, commit, push a tag `v<version>`.

## Review
