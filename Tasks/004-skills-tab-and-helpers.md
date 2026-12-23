---
status: review
owner: claude
reviewer: user
---

# Skills tab and helpers

## Goal

- One long list of all skills, in its own tab.
- Models decide themselves when to split a job between helpers.
- Rule for every job: after the split, each model reviews the skills and picks the ones it wants, to save tokens and time.

## Scope

`mission_control/skills.py`, `team.py`, `core.py`, `server.py`, `settings.py`, `web/skills.js`, `web/team.js`, `web/index.html`, `web/app.js`, `web/app.css`.

## Handoff

- Skills come from the agents' skill folders, project folders on the Desktop and in Documents, installed Claude and Codex plugins, and the CLIs' built-in sets. One entry per name; the newest version wins. On/off choices are in `.mission-control/settings.json`.
- Choosing: `skills.shortlist` ranks by shared words, with no model call (up to 8 per job, about 500 tokens). `skills.offer` copies them to `.mc-skills/` in the mission folder, `skills.menu` lists one line each, and the worker opens what it wants. The copies are removed before anything is committed. Advanced Build runs do the same. Advanced Advise runs have no file tools, so they get no skills.
- Splitting: a worker answers with a `split` JSON instead of doing the job. Mission Control checks it like a boss plan, runs the helpers (at most 4, never more connectors than the job has), then asks the worker to finish with their results.
- Fixed on the way: **Check again** on Profile → Connections always returned the cached answer.
- Verified:
  - Engine tests with fake agents: splitting, limits, one and two levels, stop, chosen skills, report.
  - Real run: Claude got 8 skills offered and opened 2 (`roblox-phone-ui`, `luau-strict-typing`).
  - Real run: Claude had no way to draw, split off the picture to Nano Banana, then finished the kit with it.
  - Skills tab: 275 skills (24 the user's own), search, switch, read, light and dark.
- Not verified: a split in a Git repository, helpers with a live connector, Codex or Antigravity choosing skills in a real run.
- Known limit: the short list matches words, so a mission in Hebrew finds few skills unless the boss writes its briefs in English.
- Next action and who takes it: the user restarts Mission Control and looks through the Skills tab.

## Review
