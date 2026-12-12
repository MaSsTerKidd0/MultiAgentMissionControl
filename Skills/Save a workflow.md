# Save a workflow

Use this when the user wants to turn a proven process into a reusable workspace skill.

1. Capture when the process applies, the input it needs, the steps that change the outcome, and how to tell whether it worked. Keep task-specific results in the task note. Write the reusable procedure as a Markdown note in `Skills/` and link it from `Skills/Skills.md`.
2. Pick a lowercase, hyphenated name. Create `.agents/skills/<name>/SKILL.md` and `.claude/skills/<name>/SKILL.md` with the same `name` and a short, specific `description` in YAML frontmatter. In the body, tell the agent to read the exact `Skills/` note from the workspace root and follow it. Copy the structure from `task-handoff`.
3. Walk through a realistic example using the procedure. Check that the native entries point to the correct note and that the skill leaves observable evidence of its result. Report what you tested and identify anything that needs a live app check.
