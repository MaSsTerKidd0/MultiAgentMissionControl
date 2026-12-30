---
status: review
owner: claude
reviewer: user
---

# Writers edit, user reviews, team browser

## Goal

The boss was the slow part of the Squish mission: 134 of 175 minutes were its own work. The user decided (2026-12-30) that workers may put in their own work while the boss only checks, that the mission waits for the user's review, and that the workers get a browser the user can watch.

## Scope

`mission_control/team.py`, `browser.py` (new), `server.py`, `projects.py`, `web/team.js`, `web/viewer.js`, `web/app.js`, `web/app.css`, `GUIDE.md`.

## Handoff

- **Whoever makes it puts it in:** a connector's editor can be several agents (`boss+codex+copilot`, or `everyone`). A job may say `"edits": false`, so writing runs at the same time and only putting in runs one by one. Default stays one editor.
- **The boss's check** is part of the job: the app stays locked until it is over. The boss gets only look-only tools. Not good: one try to fix. Still not good, or the check couldn't finish: the job failed, other edits of that app are skipped in this round, and the boss gets one more round.
- Making a way back before a change (saving a version) is an instruction to the worker, not enforced: apps differ too much.
- Helpers in such an app only look. The boss's own changes aren't checked by anyone but the user.
- In Advanced missions such an app has no editor, because there everyone works at the same time.
- **Review stop:** after a round that changed an app (default), every round, or never. Two hours without an answer puts the mission aside; it can be continued.
- **Browser:** Edge without a window, driven over its DevTools socket, offered to all four agents as an MCP server on Mission Control's own port with a key per job. Traffic goes through a small proxy that only connects to public addresses, so redirects and tricky names can't reach the PC or the home network. A private context per job; downloads are refused; password, card and code fields are never filled in.
- **No search in the browser:** DuckDuckGo, Brave, Startpage and Mojeek refuse automated browsers, and Bing gives poor results. The agents' own web searches show up as steps instead.
- Several workers in one place still take turns. Real speed needs one copy of the place per worker; not built.

- **Release:** the user asked to publish this as 0.0.5 on 2026-12-30. The new parts were not yet tried in real Roblox Studio.

## Review
