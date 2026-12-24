# Agent Workspace

Use this vault to give Codex, Claude Code, and Antigravity the same project context. Keep each assignment in its own task note so agents can work independently and leave a clear handoff.

**[Shared memory](Memory.md)** · **[New task template](Templates/Task.md)** · **[Reusable skills](Skills/Skills.md)**

## Tasks

![[Task Board.base]]

## Mission Control (desktop app)

Open **Mission Control** from the Desktop shortcut, or double-click `Mission Control.pyw`. It opens in its own window and has these screens. The sidebar lists Projects, Mission, Board, Git, Skills and History. **More** opens Images, Connectors, Usage, Memory, Obsidian, the folder and the theme switch. The Agents heading folds the agent list. The button next to the title (or Ctrl+B) collapses the sidebar to icons. Opening Mission Control while an older copy of its server is still running (not busy) replaces that server, so updates take effect. Screens:

- **Projects**: one note per project in `Projects/`, with a summary, the current state, the next step and notes. The project page shows where you left off: the next step, the last mission's outcome, the repository's branch, uncommitted files and agent branches waiting for review, and the project's open tasks. **Continue** opens a mission with the next step, the project's repository (in Build mode) and its agents. Every mission started from a project sends its brief to each agent (see **What agents get**) and is logged under `## Mission log` in the note. Tasks created from a project carry `project:` in their frontmatter, so running them brings the project's context too.
- **Mission → Boss** (the default): pick one model as the boss and write what you want. The boss splits the mission into jobs, gives them to the other agents and Nano Banana, checks what they deliver, and gives more jobs or a final answer. By default it shows you the plan first: **Start the team**, or write a change.
  - **Team & tools**: who is on the team and what each is good at, a fixed model per worker or "Boss picks", which connectors may be used and by whom, which skills the boss can attach to a job, web search, time, rounds and budget.
  - Connectors are off until you turn them on. Each has one editor, by default the boss, and the others may only look, with the tools the app itself marks as read-only. They deliver research, models and code; the boss decides what goes in and where. Nobody uses an app while another job edits it. A project remembers its own connectors and editors.
  - Files go to `Missions/Files/<mission>/<job>/`, or to one `mc/<run>-team` branch when you build in a repository.
  - **Results**: under the boss's answer, the finished files (*Created* or *Changed*) and the steps made in a connected app. Click one to read it in a pane at the side, with one tab each and the changes in green and red. Drafts stay on the job cards.
  - **Talk to the boss**: the box under its answer. While the team works, the boss reads your note at its next check, and jobs that start later see it too. After a mission, it answers or plans new jobs on the same files. The report is updated, not duplicated. **History → Talk to the boss** goes on with an older mission. Pictures can be added or pasted.
  - **Skills**: for every job, the app picks a short list of fitting skills with a word match on this PC. The worker reads one line per skill and opens only the ones it wants. The job card shows what it chose.
  - **Helpers**: a worker may split its own job, once, into up to 4 parts for other workers, then joins the results. It decides itself. Helpers never get more connectors than the job has. Set this to No, Yes, or Yes with a second level in Team & tools.
- **Mission → Advanced**: the same mission to every agent, set up one by one:
- **Mission**: write one goal, then drop, paste or attach images. Turn agents on or off and give each one an assignment, a model and, for Codex, a reasoning effort. Pick **Connectors** to let every agent use the same MCP servers for this mission. Replies stream into live lanes with status, timers, an activity log and token usage (with cost where the CLI reports it).
  - **Advise / Build in <repo>**: in Build mode each agent edits its own Git worktree of the repository, on a branch named `mc/<run>-<agent>`. It starts from the last commit, so uncommitted changes aren't included. When the agents finish, each lane shows its diff stats with **Diff**, **VS Code**, **Merge**, **Open PR** and discard. **Compare diffs** shows every agent's changes side by side.
  - **Options**: **Synthesize** has one agent merge the answers into a recommendation, listing where the agents agree and disagree. **Budget** stops Claude Code at that dollar amount. **Time limit** stops any agent.
- **Board**: a Kanban view of `Tasks/`. Drag a card to change its `status`, set the owner or reviewer, or send a task to a mission as handoff context. **Run** on a card sends the task to its owner agent. The card moves to Review when the agent finishes, and the run is logged under `## Mission runs` in the note.
- **Git**: your repositories, showing changes with a diff viewer, staging, commits, history, branches and worktrees. It also has fetch, pull and push buttons, and can open GitHub, a new issue or a pull request. Without the GitHub CLI (`gh`), pull requests open on github.com for you to finish.
- **Images**: Nano Banana image generation through Antigravity on your Google sign-in, with no API key. Choose an aspect ratio and how many images. Drop a picture to edit it. Images are saved to `Images/`, and **Use in mission** attaches one to the next mission.
- **Connectors**: the MCP servers from each agent's own config, plus shared ones in this vault's `.mcp.json`. **Check** starts a server and lists its tools.
- **Profile** (bottom of the sidebar): **Settings** holds your display name, the theme and what new missions start with (agents, model per agent, synthesizer, budget, time limit). **Connections** shows whether each agent CLI is signed in and as whom, plus your Git identity, credential helper, GitHub CLI and MCP connectors. **Sign in** opens a terminal running the CLI's own login, which you finish in the browser. **Models** lists each agent's models and lets you add one the CLI accepts but doesn't list; it then appears in the Mission screen's model menus. These settings stay on this PC in `.mission-control/settings.json`.
- **Skills**: every skill on this PC in one list: yours (agent folders and project folders on the Desktop and in Documents), your Claude plugins, and those that come with an app. Search, read, open the folder, and switch each on or off for missions. Skills that come with an app start off, because they need that app's tools. The list refreshes each time the app starts.
- **History**: every report in `Missions/`, rendered, with a link to open it in Obsidian.
- **Usage**: plan limits for each agent, as each CLI reports them, plus tokens per mission by agent (chart or table) and totals by model. The sidebar shows each agent's limit at a glance.
- **Memory**: edit `Memory.md` with a live preview.

To recreate the shortcut, run `python mission_control\install_shortcut.py`. If something goes wrong, the log is in `.mission-control/server.log`.

## Run a mission in parallel (classic launcher)

Double-click `Mission Launcher.pyw` in this folder from File Explorer. Enter one goal, choose the agents, and give each one its own assignment. You can include a task note as the handoff. Use **Add photos** to select and preview reference images. The launcher sends the mission, memory, and selected photos to each chosen CLI at the same time, then writes one report in `Missions/`.

If you’re using the desktop apps, click **Prepare app prompts** to save one prompt per agent to the report. Paste each into a separate session scoped to this vault and attach the listed photos in each app.

The launcher is for planning and review. For implementation, assign each agent a task from the board and give it its own files or Git worktree. The launcher uses the local `codex`, `claude`, and `agy` executables and their own sign-ins. [Codex CLI](https://learn.chatgpt.com/docs/non-interactive-mode) · [Claude Code CLI](https://code.claude.com/docs/en/cli-reference) · [Antigravity CLI](https://antigravity.google/docs/cli/headless/)

## Get started

1. Open this `Agent Workspace` folder as a vault in Obsidian. The task table uses Obsidian’s built-in **Bases** core plugin. You can also open the task notes directly in `Tasks/`.
2. Open the same folder as a **local project** in Codex, in the **Code** tab of Claude Desktop, and in Antigravity. Each app uses its own sign-in. For work in a separate code repo, attach that repo in the same agent session and name it in the task note.
3. Copy the [task template](Templates/Task.md) into `Tasks/`. Set the owner and give that agent the task’s path. For parallel work, use separate task notes and give each owner distinct files or a separate Git worktree if changes overlap.

### Try a handoff

Codex created [Test a handoff](Tasks/000-test-a-handoff.md). Claude Code and Antigravity each verified it from this vault. To repeat the reading check, open either app on this folder and paste this prompt:

```text
Read Memory.md and Tasks/000-test-a-handoff.md. Quote the preference Codex recorded and check whether it matches Memory.md. Reply in this chat and leave the files unchanged.
```

The vault holds the context between sessions. You decide when to start each agent and when to pass it a task.

## Setup references

- [Open an existing folder as an Obsidian vault](https://obsidian.md/help/manage-vaults)
- [Add a local project in Codex](https://learn.chatgpt.com/docs/projects)
- [Use the Code tab in Claude Desktop](https://code.claude.com/docs/en/desktop)
- [Open a workspace folder in Antigravity](https://antigravity.google/docs/customization-discovery/#workspace-folders-and-parent-directories)
