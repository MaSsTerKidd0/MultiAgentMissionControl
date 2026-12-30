"""Projects: one Obsidian note per project (`Projects/<name>.md`) that remembers where the work stands.

A project note holds a summary, the current state, the next step and notes, plus a log of the missions run
for it. Missions started from a project get the note as context and are linked back to it, so the next
mission starts from where the last one ended.
"""
import datetime as dt
import re
from pathlib import Path

from . import vault as notes
from .core import AGENTS

FOLDER = "Projects"
STATUSES = ["active", "paused", "done"]
SECTIONS = {"summary": "Summary", "state": "Current state", "next": "Next step", "notes": "Notes"}
META_FIELDS = {"status", "repo", "agents", "mode", "connectors"}
_WHO = "|".join(("boss", "everyone", "nobody", *AGENTS))
CONNECTOR = re.compile(rf"\s*(.+?)\s*\(((?:{_WHO})(?:\+(?:{_WHO}))*) edits?(, others look)?\)\s*$")


def parse_connectors(text):
    """`stage (boss edits, others look); other (codex+copilot edits)` -> [{name, editor, look}]. Readable in Obsidian too."""
    found = [CONNECTOR.match(part) for part in (text or "").split(";")]
    return [{"name": m.group(1), "editor": m.group(2), "look": bool(m.group(3))} for m in found if m]


def format_connectors(items):
    parts = [f"{str(c['name']).replace(';', ' ')} ({c.get('editor') or 'boss'} edits{', others look' if c.get('look') else ''})"
             for c in items or [] if c.get("name")]
    if len(parse_connectors("; ".join(parts))) != len(parts):
        raise ValueError("Choose who may edit with each connector.")
    return "; ".join(parts)


def _folder(vault):
    folder = vault / FOLDER
    folder.mkdir(exist_ok=True)
    return folder


def _path(vault, name):
    return notes.inside(vault, Path(FOLDER) / name)


def set_section(body, heading, text):
    """Replace (or append) the text under '## heading', keeping the other sections."""
    text = text.strip()
    pattern = re.compile(rf"(^##\s+{re.escape(heading)}[ \t]*\r?\n)(.*?)(?=^##\s|\Z)", re.M | re.S)
    if pattern.search(body):
        return pattern.sub(lambda m: f"{m.group(1)}\n{text}\n\n", body, count=1)
    log = re.search(r"^##\s+Mission log", body, re.M)
    block = f"## {heading}\n\n{text}\n\n"
    return body[:log.start()] + block + body[log.start():] if log else body.rstrip() + f"\n\n{block}"


def _excerpt(text, limit=600):
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    text = re.sub(r"^#{1,6}\s+(.+?)\s*#*$", r"**\1**", text, flags=re.M)  # keep the brief's own headings on top
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
        if text.count("```") % 2:
            text += "\n```"
    return text


def mission_outcome(body):
    """The part of a mission report that says what to do next: the synthesis recommendation, else the
    first agent's answer."""
    result = notes.section(body, "Result")  # a boss mission's final answer
    if result:
        return "Boss", _excerpt(re.sub(r"^\*By [^\n]*\*\s*", "", result))
    synthesis = notes.section(body, "Synthesis")
    if synthesis:
        rec = re.search(r"\*\*Recommendation\*\*:?\s*(.*?)(?=\n\s*(?:#{1,4}\s|\*\*Agreement)|\Z)", synthesis, re.S)
        rec_text = rec.group(1) if rec else re.sub(r"^\*By .*?\*\s*", "", synthesis, flags=re.S)
        return "Synthesis", _excerpt(rec_text)
    # Agent answers contain their own "## …" headings, so split only on the agents' section headings.
    names = "|".join(re.escape(a["name"]) for a in AGENTS.values())
    for match in re.finditer(rf"^##\s+({names})\s*\n(.*?)(?=^##\s+(?:{names})\s*$|\Z)", body, re.M | re.S):
        title, content = match.group(1), match.group(2)
        if "**Status:**" not in content:
            continue
        answer = re.split(r"\*\*Status:\*\*[^\n]*\n", content, maxsplit=1)[-1]
        answer = re.sub(r"^\*\*(Assignment|Model|Usage|Branch|Changes|Took):\*\*.*$", "", answer, flags=re.M).strip()
        if answer:
            return title, _excerpt(answer)
    return None, ""


def missions_for(vault, stem, limit=12):
    """Mission reports whose frontmatter names this project, newest first."""
    found = []
    folder = vault / "Missions"
    if not folder.is_dir():
        return found
    for path in sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            text = notes.read_text(path)
        except OSError:
            continue
        if f"project: {stem}\n" not in text and f'project: "{stem}"' not in text:
            continue
        meta, _, body = notes.split_frontmatter(text)
        mission = body.split("# Mission report", 1)[-1].strip().split("\n\n", 1)[0]
        source, outcome = mission_outcome(body)
        found.append({"file": path.name, "date": meta.get("date", ""), "status": meta.get("status", ""),
                      "mission": _excerpt(mission, 220), "outcomeFrom": source, "outcome": outcome,
                      "tokens": int(meta.get("tokens_total") or 0)})
        if len(found) >= limit:
            break
    return found


def _summary(vault, path):
    meta, _, body = notes.split_frontmatter(notes.read_text(path))
    tasks = [t for t in notes.list_tasks(vault) if t.get("project") == path.stem]
    return {
        "file": path.name, "stem": path.stem, "name": notes.title_of(body, path.stem),
        "status": meta.get("status", "active") if meta.get("status") in STATUSES else "active",
        "repo": meta.get("repo", ""), "mode": meta.get("mode", "build" if meta.get("repo") else "advise"),
        "agents": [a.strip() for a in (meta.get("agents") or "").strip("[]").split(",") if a.strip()],
        "connectors": parse_connectors(meta["connectors"]) if "connectors" in meta else None,
        "lastMission": meta.get("last_mission", ""), "updated": meta.get("updated", ""),
        "summary": notes.section(body, SECTIONS["summary"]), "next": notes.section(body, SECTIONS["next"]),
        "openTasks": sum(t["status"] != "done" for t in tasks), "modified": path.stat().st_mtime,
    }


def list_projects(vault):
    items = []
    for path in _folder(vault).glob("*.md"):
        try:
            items.append(_summary(vault, path))
        except OSError:
            continue
    order = {s: i for i, s in enumerate(STATUSES)}
    return sorted(items, key=lambda p: (order.get(p["status"], 0), -p["modified"]))


def read_project(vault, name):
    path = _path(vault, name)
    project = _summary(vault, path)
    _, _, body = notes.split_frontmatter(notes.read_text(path))
    project.update({key: notes.section(body, heading) for key, heading in SECTIONS.items()})
    project["tasks"] = [t for t in notes.list_tasks(vault) if t.get("project") == path.stem]
    project["missions"] = missions_for(vault, path.stem)
    project["git"] = None
    if project["repo"]:
        from . import gitops
        try:
            project["git"] = gitops.summary(gitops.checked(vault, project["repo"]))
        except Exception as exc:  # repo moved, not registered, git missing…
            project["git"] = {"error": str(exc)}
    return project


def create_project(vault, name, summary="", next_step="", repo="", agents=(), mode=None):
    name = name.strip()
    if not name:
        raise ValueError("Give the project a name.")
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip(" .")[:80] or "Project"
    path = _folder(vault) / f"{stem}.md"
    if path.exists():
        raise ValueError(f"A project called {stem} already exists.")
    body = (f"# {name}\n\n## Summary\n\n{summary.strip()}\n\n## Current state\n\nNot started.\n\n"
            f"## Next step\n\n{next_step.strip()}\n\n## Notes\n\n\n## Mission log\n\n")
    text = notes.set_frontmatter(body, {
        "type": "project", "status": "active", "repo": repo or "", "mode": mode or ("build" if repo else "advise"),
        "agents": ", ".join(agents), "created": dt.date.today().isoformat(), "updated": dt.date.today().isoformat()})
    path.write_text(text, encoding="utf-8")
    return path.name


def update_project(vault, name, fields):
    path = _path(vault, name)
    text = notes.read_text(path)
    meta_updates = {}
    for key in META_FIELDS & fields.keys():
        value = fields[key]
        if key == "agents" and isinstance(value, list):
            value = ", ".join(value)
        if key == "connectors":
            value = format_connectors(value)
        if key == "status" and value not in STATUSES:
            raise ValueError("Status must be active, paused or done.")
        meta_updates[key] = value or ""
    meta_updates["updated"] = dt.date.today().isoformat()
    text = notes.set_frontmatter(text, meta_updates)
    head, _, body = text.partition("\n---\n")
    for key, heading in SECTIONS.items():
        if key in fields:
            body = set_section(body, heading, str(fields[key] or ""))
    if "name" in fields and fields["name"].strip():
        body = re.sub(r"^#\s+.+$", f"# {fields['name'].strip()}", body, count=1, flags=re.M)
    path.write_text(head + "\n---\n" + body, encoding="utf-8")
    return read_project(vault, name)


def context(vault, name):
    """The brief every agent gets when a mission starts from this project."""
    project = read_project(vault, name)
    parts = [f"# Project: {project['name']}"]
    for key, heading in (("summary", "Summary"), ("state", "Current state"), ("next", "Next step"),
                         ("notes", "Notes")):
        if project.get(key):
            parts.append(f"## {heading}\n\n{project[key]}")
    if project["missions"]:
        recent = []
        for m in project["missions"][:3]:
            line = f"- {m['date'][:16].replace('T', ' ')} · {m['status']} · {m['mission']}"
            if m["outcome"]:
                line += f"\n  Outcome ({m['outcomeFrom']}): " + m["outcome"].replace("\n", "\n  ")
            recent.append(line)
        parts.append("## Recent missions (newest first)\n\n" + "\n".join(recent))
    git = project.get("git") or {}
    if git and not git.get("error"):
        line = f"Branch `{git['branch']}`, {git['changes']} uncommitted file(s)"
        if git["pending"]:
            line += ", agent branches awaiting review: " + ", ".join(b["name"] for b in git["pending"][:5])
        parts.append(f"## Repository\n\n{line}.")
    open_tasks = [t for t in project["tasks"] if t["status"] != "done"]
    if open_tasks:
        parts.append("## Open tasks\n\n" + "\n".join(f"- [{t['status']}] {t['title']} (owner: {t['owner']})"
                                                       for t in open_tasks[:10]))
    return project, "\n\n".join(parts)


def log_run(vault, name, line, report=None):
    """Append to '## Mission log' and remember the last mission."""
    path = _path(vault, name)
    text = notes.read_text(path)
    updates = {"updated": dt.date.today().isoformat()}
    if report:
        updates["last_mission"] = report
    text = notes.set_frontmatter(text, updates)
    if "\n## Mission log" in text:
        head, tail = text.split("\n## Mission log", 1)
        rest = tail.split("\n## ", 1)
        block = (rest[0].rstrip() or "\n") + f"\n- {line}\n"
        text = head + "\n## Mission log" + block + ("\n## " + rest[1] if len(rest) > 1 else "")
    else:
        text = text.rstrip() + f"\n\n## Mission log\n\n- {line}\n"
    path.write_text(text, encoding="utf-8")
