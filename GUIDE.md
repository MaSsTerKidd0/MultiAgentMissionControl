# Mission Control: set up and use

Mission Control runs several AI agents on one mission. You pick one as the boss. It plans the work, gives jobs to the others, checks what they deliver and answers you.

It comes with **no accounts and no keys**. Everyone who installs it signs in with their own.

## 1. What you need

- Windows 10 or 11, 64-bit, with Microsoft Edge (Windows includes it).
- [Git for Windows](https://git-scm.com/download/win), or `winget install Git.Git`. Codex and the Git screen need it.
- At least one of these agents. More agents means the boss has more helpers.

| Agent | Install in PowerShell | Sign in | Account |
| --- | --- | --- | --- |
| Claude Code | `winget install Anthropic.ClaudeCode` | `claude auth login` | Claude |
| Codex | `winget install OpenAI.Codex` | `codex login` | ChatGPT |
| Antigravity (also makes images) | `irm https://antigravity.google/cli/install.ps1 \| iex` | `agy login` | Google |
| GitHub Copilot | `winget install GitHub.Copilot` | `copilot login` | GitHub |

Which plans include each agent, and how much you can use it, is up to each company. Missions use your own limits or credits.

[Obsidian](https://obsidian.md) is optional. It is a nice way to read the notes.

## 2. Install

1. Download `MissionControl-Setup-0.0.5.exe` from the [Releases page](https://github.com/MaSsTerKidd0/MultiAgentMissionControl/releases).
2. Run it. It installs for your Windows user only and doesn't ask for administrator rights.
3. Open **Mission Control** from the Start menu.

**Windows may show "Windows protected your PC".** The installer isn't signed with a paid certificate, so Windows doesn't know it. To check that your file is the original, compare its SHA-256 with the one on the release page:

```powershell
Get-FileHash .\MissionControl-Setup-0.0.5.exe
```

If they match, choose **More info**, then **Run anyway**. If they don't, delete the file.

## 3. Connect your accounts

1. In Mission Control, open **Profile** (bottom left), then **Connections**.
2. Press **Sign in** next to an agent. A terminal opens with that agent's own login. Finish it in your browser.
3. Press **Check again**. The agent should say **Signed in**.

Mission Control only asks each agent whether it is signed in. It never sees your password or token.

If you installed an agent while Mission Control was open, press **Rescan** in the sidebar.

### Using an API key instead (optional)

You don't need one. If you want an agent to use a key, open **Profile → Settings → API keys → Open that folder**, copy `.env.example` to `.env`, and fill in the line you need. The key stays in that file on your PC. Restart Mission Control after a change. A key is billed by the company that issued it.

Never send your `.env` file to anyone.

## 4. Your first mission

1. Open **Mission**. **Boss** mode is already on.
2. Pick the boss, for example Claude Code.
3. Write what you want, for example: *Research three names for a coffee shop, then make a simple logo picture for the best one.*
4. Press **Run**. The boss shows its plan.
5. Press **Start the team**, or write what to change and press **Change the plan**.
6. When it is done, look at **Results** under the boss's answer: the finished files, marked *Created* or *Changed*, and the steps made in a connected app. Click one to open it at the side. Each opens in its own tab, and **What changed** shows new lines in green and old ones in red. **Open files** opens the folder, and the report is under **History**.
7. Not quite right? Write to the boss in the box under its answer, for example *make the logo blue*. You can add a picture. The boss answers, or gives the team new jobs.

You can also write while the team works: the boss reads it at its next check. To go on with an older mission, open it in **History** and press **Talk to the boss**.

## 5. Team & tools

Press the team button next to the boss to choose:

- **Workers:** who may work, what each is good at, and which model it uses.
- **Connectors:** MCP servers such as Blender or Roblox Studio. They are off until you turn them on. Each app has one editor, by default the boss. The others may look at it and hand in research, models and code, and the boss decides what goes in and where. Changes in the app are real, so save your work first. A project remembers its connectors.
- **Whoever makes it puts it in:** choose this for an app when the boss would do too much of the work. The workers you tick put their own work into the app, one at a time. The boss looks at the app after each change. If something is wrong, the worker gets one try to fix it. If it is still wrong, nothing else is changed in that app until the boss has decided what to do.
- **Wait for my review:** after a round that changed a connected app, the team waits. Try the result, then press **Looks good, go on**, or write what should change. After two hours without an answer the mission is put aside, and you can go on with it later. You can also choose every round, or never.
- **Browser:** workers can open public web pages in a browser of their own, and you can watch. Needs Microsoft Edge.
- **Helpers:** whether a worker may split its job between other workers.
- **Limits:** minutes per job, rounds of work, web search and a budget for Claude.
- **Stop under:** how much of a worker's plan must stay unused, 10% at first. Below that, it gets no new jobs, and the boss gives them to someone else. A job that already started is finished. The boss can't start a mission under its own number, but it may still finish one. `0` means never stop.

The boss sees how much of each plan is left. It gives big jobs to workers with plenty left, and only small ones to a worker under 25%. The app gets the numbers from the agents' own programs, and that uses no tokens. When a number isn't known, that worker is never stopped.

Connectors you already set up in Claude Code, Codex, Antigravity or Copilot show up by themselves. Add others under **More → Connectors**.

## 6. The other screens

- **Projects:** one note per project. It remembers where you stopped, and every mission started from it gets that context.
- **Board:** tasks as cards. **Run** gives a card to its owner.
- **Watching the browser:** the pane at the side opens when a worker opens its first page. Click a step to see how the page looked then, or press **Watch** on a job. The browser is empty: it has none of your sign-ins, and it can't open anything on your PC or home network. It never fills in passwords or card numbers. Workers search with their own web search, because search sites refuse automated browsers. Copilot has no web search, so it only opens addresses. The pictures are gone when you close Mission Control; the list of pages stays in the report.
- **Git:** changes, commits and branches of your repositories. When agents build in a repository, they work on their own branch, and nothing reaches your code until you merge it.
- **Skills:** all skills on your PC. Workers pick from the ones that are on.
- **Images:** make pictures with Nano Banana. Needs Antigravity.
- **Usage:** tokens per mission and what is left of each plan. **Check now** asks the agents again.
- **Mission → Advanced:** every agent answers the same mission, and you set up each one.

## 7. Where your things are

| What | Where |
| --- | --- |
| Notes, missions, images | `Documents\Mission Control` |
| Settings and optional `.env` | `%LOCALAPPDATA%\MissionControl` |
| The program | `%LOCALAPPDATA%\Programs\Mission Control` |

Updating or removing the program keeps the first two. Delete them yourself if you want everything gone.

Missions are sent to the AI companies whose agents you use. Don't put secrets in a mission, a note or `Memory.md`.

## 8. Updates

When there is a newer version, **Update to …** appears at the bottom of the sidebar. Click it to read what is new, then choose **Update now** or **Later**. The app downloads the installer from this project's GitHub page, checks it, closes for a few seconds and comes back as the new version. Your notes and settings stay. It never updates by itself, and not during a mission. The first time you open a new version, a **What's new** window shows what changed.

Once a day it asks GitHub for the public list of versions. Nothing about you or your notes is sent. You can switch that off under **Profile → Settings → Updates**.

**Coming from 0.0.1?** That version can't update itself yet. Download the new installer once and run it over the old one.

## 9. If something goes wrong

- **An agent says "Not installed":** open a new PowerShell and run its command, such as `claude --version`. If that works, restart Mission Control.
- **An agent fails at once:** check **Profile → Connections**. It may be signed out or over its limit.
- **"Close Mission Control" during setup:** close the window, wait about 30 seconds, then press Retry.
- **An update didn't work:** your old version still runs. Try again, or download the installer from the Releases page. The log is `%LOCALAPPDATA%\MissionControl\updates\last-update.log`.
- **No window opens:** open `http://127.0.0.1:47832` in Edge, and look at `Documents\Mission Control\.mission-control\server.log`.

Report problems under [Issues](https://github.com/MaSsTerKidd0/MultiAgentMissionControl/issues). Remove names, paths and keys from anything you paste there.

## Run from source instead

You need Python 3.12 and Git.

```powershell
git clone https://github.com/MaSsTerKidd0/MultiAgentMissionControl.git
cd MultiAgentMissionControl
python -m pip install pillow
python "Mission Control.pyw"
```

From source, notes and settings stay in the project folder, and an optional `.env` goes there too. Git ignores your missions, projects, images, settings and `.env`.
