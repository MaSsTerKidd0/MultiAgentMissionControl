"""What a boss mission left behind: the finished files, what changed in them, and what was done in a live app."""
import difflib
import os
import re
import subprocess
from pathlib import Path

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif")
MAX_TEXT = 400_000
# Opened with a click in their usual program. Anything that could run code is only shown in its folder.
OPENS = PICTURES + (".svg", ".txt", ".md", ".csv", ".json", ".pdf", ".docx", ".xlsx", ".pptx", ".glb", ".gltf", ".fbx", ".obj",
                    ".stl", ".blend", ".psd", ".mp3", ".wav", ".ogg", ".mp4", ".webm", ".luau", ".lua")


def _git(*args):
    from . import gitops
    return gitops.git(*args, check=False)


def _span(workspace):
    return f"{workspace['base']}...{workspace['branch']}"


def previous(run, file):
    """The version a corrected copy is based on: the same file name from the latest earlier job."""
    name, before = Path(file).name.lower(), None
    for job in sorted(run.jobs, key=lambda j: j["ended"] or 0):
        for other in job["files"]:
            if other == file:
                return before
            if Path(other).name.lower() == name:
                before = other
    return before


def _line_counts(old, new):
    diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0))[2:]
    return sum(d.startswith("+") for d in diff), sum(d.startswith("-") for d in diff)


def _text(path):
    """The text of a file, or None when it isn't text."""
    try:
        if path.stat().st_size > 5_000_000:
            return None
        data = path.read_bytes()
        return None if b"\0" in data[:4000] else data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def collect(run):
    """[{file, note, kind, add, del}]. In a repository: everything on the branch. Otherwise the files the boss marked as
    finished, or the newest copy of each file when it marked none."""
    notes = {str(m.get("file", "")).replace("\\", "/").strip("/"): re.sub(r"\s+", " ", str(m.get("note") or ""))[:160]
             for m in run.marked if isinstance(m, dict)}
    if run.repo:
        if not run.workspace:
            return []
        kinds, items = {}, []
        for line in _git(run.repo, "diff", "--name-status", "--no-renames", _span(run.workspace)).splitlines():
            state, _, file = line.partition("\t")
            kinds[file] = {"A": "created", "D": "deleted"}.get(state[:1], "changed")
        for line in _git(run.repo, "diff", "--numstat", "--no-renames", _span(run.workspace)).splitlines():
            add, gone, file = line.split("\t", 2)
            items.append({"file": file, "note": notes.get(file, ""), "kind": kinds.get(file, "changed"),
                          "add": int(add) if add.isdigit() else 0, "del": int(gone) if gone.isdigit() else 0})
        return items[:200]
    there = run.list_files()
    chosen = [f for f in notes if f in there]
    if not chosen:
        newest = {}
        for job in sorted(run.jobs, key=lambda j: j["ended"] or 0):
            for file in job["files"]:
                if file in there:
                    newest.pop(Path(file).name.lower(), None)
                    newest[Path(file).name.lower()] = file
        chosen = list(newest.values())
    items = []
    for file in chosen[:60]:
        item = {"file": file, "note": notes.get(file, ""), "kind": "created", "add": 0, "del": 0}
        before = previous(run, file)
        if before and before in there:
            old, new = _text(run.folder / before), _text(run.folder / file)
            if old is not None and new is not None and old != new:
                item["add"], item["del"] = _line_counts(old, new)
            item["kind"] = "changed"
        items.append(item)
    return items


def connector_call(servers, line):
    """(label, tool, detail) when a log line is a call to one of these connectors. Each agent logs calls its own way."""
    names = {s["name"]: s["label"] for s in servers}
    match = (re.match(r"Connector · mcp__(?P<app>.+?)__(?P<tool>[\w-]+)\s*(?P<detail>.*)", line, re.S)
             or re.match(r"(?:Connector|Approved connector call) · (?P<app>[\w-]+)\.(?P<tool>[\w-]+)\s*(?P<detail>.*)", line, re.S))
    if not match:  # Copilot writes "<app>-<tool>"
        name = next((n for n in sorted(names, key=len, reverse=True) if line.startswith(n + "-")), None)
        match = name and re.match(rf"(?P<app>{re.escape(name)})-(?P<tool>[\w-]+)(?: · )?(?P<detail>.*)", line, re.S)
    if not match or match["app"] not in names:
        return None
    return names[match["app"]], match["tool"], match["detail"]


def app_change(servers, job, line):
    """{app, job, tool, detail} when this log line of a job is an editing call in a live app, otherwise None."""
    call = connector_call(servers, line)
    if not call or job.get("access", {}).get(call[0]) != "edit":
        return None
    looks = next((s.get("look_tools") or [] for s in servers if s["label"] == call[0]), [])
    return None if call[1] in looks else {"app": call[0], "job": job["title"], "tool": call[1], "detail": call[2][:300]}


# ---------------- one file, for the viewer ----------------

def locate(run, file):
    """The real path of a mission file. Refuses everything outside the mission's folder."""
    file = str(file or "").replace("\\", "/")
    if not run.folder or not file or ".git" in Path(file).parts:
        raise ValueError("That file isn't part of this mission.")
    path = (run.folder / file).resolve()
    if not path.is_relative_to(run.folder.resolve()):
        raise ValueError("That file isn't part of this mission.")
    return path


def read(run, file):
    path = locate(run, file)
    file = path.relative_to(run.folder.resolve()).as_posix()
    data = {"file": file, "kind": "other", "text": "", "diff": "", "before": "", "cut": False,
            "size": path.stat().st_size if path.is_file() else 0, "exists": path.is_file(), "opens": path.suffix.lower() in OPENS}
    text = _text(path) if path.is_file() else None
    if run.repo and run.workspace:
        if path.is_file() and run.state in ("running", "saving"):  # not committed yet
            data["diff"] = _git(run.folder, "diff", run.workspace["base"], "--", file)
        else:
            data["diff"] = _git(run.repo, "diff", _span(run.workspace), "--", file)
        if text is None and not path.is_file():  # the branch's folder was removed after a merge
            text = _git(run.repo, "show", f"{run.workspace['branch']}:{file}") or None
    elif text is not None:
        before = previous(run, file)
        old = _text(run.folder / before) if before else None
        if old is not None:
            data["before"] = before
            data["diff"] = "\n".join(difflib.unified_diff(old.splitlines(), text.splitlines(), before, file, lineterm=""))
    if path.suffix.lower() in PICTURES and path.is_file():
        data["kind"] = "picture"
    elif text is not None:
        data["kind"] = "markdown" if path.suffix.lower() in (".md", ".markdown") else "text"
        data["text"], data["cut"] = text[:MAX_TEXT], len(text) > MAX_TEXT
    data["diff"] = data["diff"][:MAX_TEXT]
    return data


def open_file(run, file, show):
    path = locate(run, file)
    if not path.is_file():
        raise ValueError("The file isn't there any more.")
    if show or path.suffix.lower() not in OPENS:
        subprocess.Popen(f'explorer /select,"{path}"')
    else:
        os.startfile(path)
