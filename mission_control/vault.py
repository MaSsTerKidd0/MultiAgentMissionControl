"""Obsidian vault access: tasks (with YAML frontmatter), mission reports, and shared memory."""
import json
import re
from pathlib import Path

COLUMNS = ["ready", "in-progress", "review", "blocked", "done"]
ALIASES = {"todo": "ready", "open": "ready", "backlog": "ready", "doing": "in-progress", "active": "in-progress",
           "in progress": "in-progress", "wip": "in-progress", "started": "in-progress", "complete": "done",
           "completed": "done", "closed": "done", "waiting": "blocked", "paused": "blocked"}


def inside(vault, relative, suffixes=(".md",)):
    path = (vault / relative).resolve()
    if not path.is_relative_to(vault.resolve()) or path.suffix.lower() not in suffixes:
        raise ValueError(f"Not a permitted vault file: {relative}")
    return path


def read_text(path):
    return path.read_text(encoding="utf-8-sig")


def split_frontmatter(text):
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, [], text
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            meta = {}
            for line in lines[1:end]:
                if ":" in line and not line.startswith((" ", "\t", "-")):
                    key, value = line.split(":", 1)
                    value = value.strip()
                    if len(value) > 1 and value[0] == value[-1] == '"':
                        try:  # written by yaml_value / json.dumps: undo the escaping (Windows paths)
                            value = json.loads(value)
                        except ValueError:
                            value = value[1:-1]
                    meta[key.strip()] = value.strip('"').strip("'")
            return meta, lines[1:end], "".join(lines[end + 1:])
    return {}, [], text


def yaml_value(value):
    value = str(value).strip()
    if not value or re.search(r"[:#,\[\]{}&*!|>'\"%@`]", value) or value != value.strip():
        return json.dumps(value, ensure_ascii=False)
    return value


def set_frontmatter(text, updates):
    meta, raw, body = split_frontmatter(text)
    lines = [line.rstrip("\r\n") for line in raw]
    for key, value in updates.items():
        rendered = f"{key}: {yaml_value(value)}"
        for index, line in enumerate(lines):
            if re.match(rf"^{re.escape(key)}\s*:", line):
                lines[index] = rendered
                break
        else:
            lines.append(rendered)
    if not raw and not meta:
        body = text
    return "---\n" + "\n".join(lines) + "\n---\n" + body.lstrip("\r\n")


def normalize_status(status):
    status = (status or "ready").strip().lower()
    status = ALIASES.get(status, status)
    return status if status in COLUMNS else "ready"


def title_of(body, fallback):
    match = re.search(r"^#\s+(.+)$", body, re.M)
    return match.group(1).strip() if match else fallback


def section(body, heading):
    match = re.search(rf"^##\s+{heading}\s*$(.*?)(?=^##\s|\Z)", body, re.M | re.S)
    return match.group(1).strip() if match else ""


# ---------- tasks ----------

def list_tasks(vault):
    folder = vault / "Tasks"
    folder.mkdir(exist_ok=True)
    tasks = []
    for path in sorted(folder.glob("*.md")):
        try:
            meta, _, body = split_frontmatter(read_text(path))
        except OSError:
            continue
        goal = re.sub(r"\s+", " ", section(body, "Goal"))[:220]
        tasks.append({
            "file": path.name, "title": title_of(body, path.stem), "goal": goal,
            "status": normalize_status(meta.get("status")), "rawStatus": meta.get("status", ""),
            "owner": meta.get("owner", "unassigned"), "reviewer": meta.get("reviewer", "unassigned"),
            "priority": meta.get("priority", ""), "project": meta.get("project", ""), "modified": path.stat().st_mtime,
        })
    return tasks


def read_task(vault, name):
    path = inside(vault, Path("Tasks") / name)
    text = read_text(path)
    meta, _, body = split_frontmatter(text)
    return {"file": path.name, "meta": meta, "body": body, "title": title_of(body, path.stem)}


def update_task(vault, name, fields):
    allowed = {k: v for k, v in fields.items() if k in {"status", "owner", "reviewer", "priority", "project"}}
    path = inside(vault, Path("Tasks") / name)
    path.write_text(set_frontmatter(read_text(path), allowed), encoding="utf-8")
    return read_task(vault, name)


def create_task(vault, title, goal="", owner="unassigned", reviewer="unassigned", status="ready", scope="",
                project=""):
    folder = vault / "Tasks"
    folder.mkdir(exist_ok=True)
    numbers = [int(m.group(1)) for p in folder.glob("*.md") if (m := re.match(r"(\d+)-", p.name))]
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "task"
    path = folder / f"{(max(numbers) + 1 if numbers else 1):03d}-{slug}.md"
    template = vault / "Templates" / "Task.md"
    if template.is_file():
        text = read_text(template)
        text = re.sub(r"^#\s+.*$", f"# {title}", text, count=1, flags=re.M)
        if goal:
            text = re.sub(r"(^##\s+Goal[ \t]*\n)(.*?)(?=^##\s)", lambda m: f"{m.group(1)}\n{goal}\n\n", text,
                          count=1, flags=re.M | re.S)
        if scope:
            text = re.sub(r"(^##\s+Scope[ \t]*\n)(.*?)(?=^##\s)", lambda m: f"{m.group(1)}\n{scope}\n\n", text,
                          count=1, flags=re.M | re.S)
    else:
        text = f"---\n---\n# {title}\n\n## Goal\n\n{goal}\n\n## Scope\n\n{scope}\n\n## Handoff\n\n## Review\n"
    text = set_frontmatter(text, {"status": status, "owner": owner, "reviewer": reviewer,
                                  **({"project": project} if project else {})})
    path.write_text(text, encoding="utf-8")
    return path.name


# ---------- missions ----------

def list_missions(vault, limit=200):
    folder = vault / "Missions"
    folder.mkdir(exist_ok=True)
    paths = sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    missions = []
    for path in paths:
        try:
            meta, _, body = split_frontmatter(read_text(path))
        except OSError:
            continue
        intro = body.split("# Mission report", 1)[-1].strip()
        summary = re.split(r"\n(?=#|Context note:|Photo references:|Project:)", intro, maxsplit=1)[0].strip()
        agents = re.findall(r"^##\s+(.+?)\s*\n(?:(?!#).*\n)*?\*\*Status:\*\*\s*([^\n·]+)", body, re.M)
        if meta.get("boss"):  # a boss mission lists its workers in the Plan table
            plan = section(body, "Plan")
            agents = [(w.split("·")[0], s) for w, s in re.findall(r"^\|[^|]+\|\s*([^|]+?)\s*\|[^|]*\|\s*(\w[\w ]*?)\s*\|$", plan, re.M)
                      if w != "Worker"]
        missions.append({
            "file": path.name, "modified": path.stat().st_mtime, "summary": re.sub(r"\s+", " ", summary)[:260],
            "agents": [{"name": n.strip(), "status": s.strip()} for n, s in agents],
            "status": meta.get("status", ""), "tokens": int(meta.get("tokens_total") or 0),
            "project": meta.get("project", ""),
            "talk": (vault / ".mission-control" / "runs" / f"{path.stem}.json").is_file(),
            "cost": float(meta["cost_usd"]) if meta.get("cost_usd") else None,
        })
    return missions


def log_task_run(vault, name, line, status=None):
    """Append a line under '## Mission runs' in a task note, optionally moving it to a new status."""
    path = inside(vault, Path("Tasks") / name)
    text = read_text(path)
    if status:
        text = set_frontmatter(text, {"status": status})
    if "\n## Mission runs" in text:
        head, tail = text.split("\n## Mission runs", 1)
        rest = tail.split("\n## ", 1)
        block = rest[0].rstrip() + f"\n- {line}\n"
        text = head + "\n## Mission runs" + block + ("\n## " + rest[1] if len(rest) > 1 else "")
    else:
        text = text.rstrip() + f"\n\n## Mission runs\n\n- {line}\n"
    path.write_text(text, encoding="utf-8")


USAGE_ROW = re.compile(r"^\|\s*([^|*]+?)\s*\|\s*([^|]*?)\s*\|\s*([\d,]+)\s*\|\s*([\d,]+)\s*\|\s*([\d,]+)\s*\|\s*\$?([\d.]+|—)\s*\|",
                       re.M)


def usage_history(vault, limit=500):
    """Token usage per mission and agent, read back from the reports' Usage tables (oldest first)."""
    folder = vault / "Missions"
    rows = []
    for path in sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime)[-limit:]:
        try:
            meta, _, body = split_frontmatter(read_text(path))
        except OSError:
            continue
        usage = body.split("## Usage", 1)
        if len(usage) < 2:
            continue
        table = usage[1].split("\n## ", 1)[0]
        agents = {}
        for name, model, inp, cached, out, cost in USAGE_ROW.findall(table):
            if inp.replace(",", "") in ("", "0") and out.replace(",", "") in ("", "0") and cost in ("—", "0"):
                continue  # an agent that never ran (not signed in, missing CLI)
            agents[name] ={"model": model, "input": int(inp.replace(",", "")), "cached": int(cached.replace(",", "")),
                            "output": int(out.replace(",", "")), "cost": None if cost == "—" else float(cost)}
        rows.append({"file": path.name, "date": meta.get("date") or "", "status": meta.get("status", ""),
                     "tokens": int(meta.get("tokens_total") or 0),
                     "cost": float(meta["cost_usd"]) if meta.get("cost_usd") else None, "agents": agents})
    return rows


def read_mission(vault, name):
    path = inside(vault, Path("Missions") / name)
    meta, _, body = split_frontmatter(read_text(path))
    return {"file": path.name, "meta": meta, "body": body, "path": str(path)}


# ---------- memory ----------

def read_memory(vault):
    path = vault / "Memory.md"
    return read_text(path) if path.is_file() else "# Shared memory\n"


def write_memory(vault, text):
    (vault / "Memory.md").write_text(text, encoding="utf-8")
