---
status: review
owner: claude
reviewer: user
---

# Talk to the boss

## Goal

The user can write to the boss during a mission, after it, and later, and the boss acts on it.

## Scope

`mission_control/team.py`, `server.py`, `vault.py`, `web/team.js`, `web/app.js`, `web/app.css`.

## Handoff

- `TeamRun.say` adds a message. While the team works, the boss gets it at its next check, with room for one more round; jobs that start later see it as "The user added later". After a mission it starts the same run again: same files, same report, a fresh budget and rounds. New jobs wait for the user's OK when "Show me the plan" is on.
- A message that arrives while the boss writes its last answer makes it decide again. While the report is saved, messages are refused with a clear text, so none gets lost.
- Finished missions are kept in `.mission-control/runs/<report>.json` (git-ignored), without connector settings, because those may hold keys. History shows **Talk to the boss** for them.
- The user's pictures go along at every check, because each check is a new session for the boss.
- Verified: 21 checks with fake agents. Real missions with Claude: a note during the work, a picture after a restart from History.
- Not verified: talking about a mission in a Git repository whose branch was merged meanwhile, or with a live connector.

## Review
