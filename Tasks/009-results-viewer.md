---
status: review
owner: claude
reviewer: user
---

# Results and side viewer

## Goal

After a boss mission, show what was created and changed, and open it at the side in tabs when the user wants to.

## Scope

`mission_control/results.py`, `team.py`, `server.py`, `images.py`, `core.py`, `web/viewer.js`, `web/team.js`, `web/index.html`, `web/app.css`.

## Handoff

- Finished files: the boss marks them with a short note in its final answer. Without marks, the newest copy of each file counts. In a repository, everything on the mission's branch is listed.
- Changed: a corrected copy is compared with the same file name from an earlier job. In a repository, Git gives the difference.
- Connected apps: Mission Control's own log gives the editing calls, in order. Calls that only look are left out. The list shows what was asked of the app, not whether it looks right there.
- Viewer: only files inside the mission's folder. HTML is shown as text. **Open** works for documents, pictures and similar; everything else is only shown in its folder.
- Also fixed: Nano Banana's reason for a missing picture is shown, and the boss sees Copilot's connector calls.
- Verified: files, corrections, a Git repository with a removed work folder, all four agents with a stand-in app, reopening from History after a restart, dark and light, a narrow window.
- Not verified: live Blender or Roblox Studio, and a real Nano Banana picture in the Results box (Google had no capacity; a sample picture was used).

## Review
