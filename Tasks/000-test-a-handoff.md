---
status: done
owner: codex
reviewer: "claude, antigravity"
---

# Test a handoff

## Goal

Confirm that two agent apps can read the same memory and take turns updating the same task note.

## Scope

Use the vault folder. Change only this note.

1. **Codex** reads `Memory.md`, records one working preference in the handoff, names either `claude` or `antigravity` as the reviewer based on which app the user wants to try, and sets `status: review`. If the reviewer is still undecided, leave `reviewer: unassigned` and let the user's next prompt select it.
2. **Claude Code or Antigravity** checks the handoff against `Memory.md`, writes the verdict under Review, and sets `status: done` if it matches. If it differs, record what needs correcting and set `status: ready` for Codex.

## Handoff

- **Shared preference** — Keep assignments separate and save useful workflows as reusable skills.
- **Verified** — Codex read this preference in `Memory.md` and recorded it here.
- **Next** — Claude Code or Antigravity verifies the wording against `Memory.md` and records its finding under Review.

## Review

- **Claude Code Desktop** opened this folder as a local project and read `Memory.md` and this task. It quoted the preference word for word, identified the task’s `review` status, and described the next reviewer action.
- **Antigravity Desktop** opened the same folder as a local project and independently returned the same preference, status, and next action from both files.
- Both reviewers replied in their own chats. Codex recorded their verdicts here and closed the task after both checks passed.
