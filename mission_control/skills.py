"""Every skill on this PC in one list, and a short list of the fitting ones for each job.

Each CLI loads skills only from its own folder. Mission Control reads the SKILL.md files itself, so a skill made for one
agent or one project works for all of them.

To save tokens, no job ever gets the whole list or a skill's full text. `shortlist` compares words on this PC (no model
call) and the worker sees one line per fitting skill; it opens only the files it decides to use (`menu`).
"""
import json
import math
import os
import re
import shutil
import threading
import time
from pathlib import Path

HOME = Path.home()
COPIES = ".mc-skills"            # where a mission folder holds the skills offered to its workers
MAX_FOLDER = 3 * 1024 * 1024     # a skill's extra files are copied for the worker only up to this size
MENU, BOSS_MENU = 8, 15          # how many skills a worker / the boss is shown
GROUPS = {"yours": "Your skills", "plugins": "Plugins", "apps": "Come with an app"}
SKIP_DIRS = {"node_modules", "appdata", "venv", ".venv", "site-packages", "__pycache__", "dist", "build", ".git", ".trash",
             "library", "temp", ".tmp", "missions", ".mission-control", COPIES}
COMMON = set("""a an and any are as at be by can do each for from get has have how if in into is it its make may more must new not
of on one only or our out so some such than that the their them then there these this to up use used user users using want
wants was we what when where which who will with work works you your skill skills whenever also all about file files task
tasks job create build add need needs asks ask""".split())

_lock = threading.Lock()
_heads = {}                      # path -> (mtime, name, about, size)
_cache = {"key": None, "at": 0.0, "items": []}
_scan = {"running": False}


# ---------------- finding skills ----------------

def _describe(text):
    """The name and description from SKILL.md's frontmatter (the description may be a folded block)."""
    match = re.match(r"^\s*---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.S)
    head = match.group(1) if match else ""
    name = re.search(r"^name:\s*(.+)$", head, re.M)
    about = re.search(r"^description:\s*(?:[>|][+-]?\s*\n)?(.*?)(?=^[\w-]+:|\Z)", head, re.M | re.S)
    clean = lambda value: re.sub(r"\s+", " ", value).strip().strip("\"'")
    return clean(name.group(1)) if name else "", clean(about.group(1)) if about else ""


def _head(path):
    stat = path.stat()
    known = _heads.get(str(path))
    if known and known[0] == stat.st_mtime:
        return known
    name, about = _describe(path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n"))
    _heads[str(path)] = (stat.st_mtime, name or path.parent.name, about, stat.st_size)
    return _heads[str(path)]


def _json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _sources(vault, project_paths):
    """Yield (group, where it comes from, on by default, SKILL.md path)."""
    for folder, source in ((vault / ".claude" / "skills", "This workspace"), (HOME / ".claude" / "skills", "Claude Code"),
                           (HOME / ".codex" / "skills", "Codex"), (HOME / ".agents" / "skills", "Shared"),
                           (HOME / ".gemini" / "skills", "Antigravity"), (HOME / ".copilot" / "skills", "GitHub Copilot")):
        for path in folder.glob("[!.]*/SKILL.md"):
            yield "yours", source, True, path
    for path in map(Path, project_paths):
        yield "yours", project_of(path), True, path
    for plugin in (HOME / ".claude" / "plugins" / "synced").glob("*/*/.claude-plugin/plugin.json"):
        name = _json(plugin).get("name") or plugin.parent.parent.name
        for path in plugin.parent.parent.glob("skills/*/SKILL.md"):
            yield "plugins", name, True, path
    # The rest is written for the tools of the app it ships with, so it starts switched off.
    versions = {}
    for folder in (HOME / ".codex" / "plugins" / "cache").glob("*/*/*"):
        key = folder.parent
        try:
            if folder.is_dir() and (key not in versions or folder.stat().st_mtime > versions[key].stat().st_mtime):
                versions[key] = folder
        except OSError:
            continue  # a folder link Windows doesn't let us follow
    for plugin, folder in versions.items():
        for path in folder.glob("skills/*/SKILL.md"):
            yield "apps", f"Codex · {plugin.name}", False, path
    for folder, source in ((HOME / ".claude" / "skills" / "synced", "Claude app"), (HOME / ".codex" / "skills" / ".system", "Codex"),
                           (HOME / ".gemini" / "antigravity-cli" / "builtin" / "skills", "Antigravity")):
        for path in folder.glob("*/*/SKILL.md" if source == "Claude app" else "*/SKILL.md"):
            yield "apps", source, False, path


def project_of(path):
    """The project folder a skill was found in: the last folder above the skill that isn't a skills container."""
    parts = [p for p in path.parent.parent.parts if not p.startswith(".") and not re.search(r"skills?$", p, re.I)]
    return parts[-1] if parts else path.parent.name


def scan_projects(vault, seconds=90):
    """Look through Desktop and Documents for skills kept inside project folders. Returns their paths."""
    found, deadline, own = [], time.monotonic() + seconds, vault.resolve()
    roots = []
    for name in ("Desktop", "Documents"):
        for root in (HOME / name, HOME / "OneDrive" / name):
            if root.is_dir() and root.resolve() not in roots:
                roots.append(root.resolve())
    stack = [(str(root), 0) for root in roots]
    while stack and time.monotonic() < deadline:
        folder, depth = stack.pop()
        try:
            with os.scandir(folder) as entries:
                entries = list(entries)
        except OSError:
            continue
        if any(e.name == "SKILL.md" for e in entries):
            found.append(str(Path(folder) / "SKILL.md"))
            continue  # what is below belongs to this skill
        if depth < 9:
            stack.extend((e.path, depth + 1) for e in entries if e.name.lower() not in SKIP_DIRS
                         and e.is_dir(follow_symlinks=False) and Path(e.path) != own)
    return sorted(found)


def rescan(vault, done=None):
    """Search the project folders in the background and remember the result."""
    from . import settings
    with _lock:
        if _scan["running"]:
            return
        _scan["running"] = True

    def work():
        try:
            settings.save_skill_paths(scan_projects(vault))
            _cache["key"] = None
        finally:
            _scan["running"] = False
            if done:
                done()

    threading.Thread(target=work, daemon=True).start()


def inventory(vault):
    """All skills, one per name: [{id, name, about, group, source, path, copies, size, modified, on}]."""
    from . import settings
    saved = settings.load()
    choices, project_paths = saved.get("skills") or {}, saved.get("skillPaths") or []
    key = json.dumps([choices, project_paths, str(vault)], sort_keys=True)
    with _lock:
        if _cache["key"] == key and time.time() - _cache["at"] < 30:
            return _cache["items"]
    found, order = {}, list(GROUPS)
    for group, source, default, path in _sources(vault, project_paths):
        try:
            modified, name, about, size = _head(path)
        except OSError:
            continue  # moved or deleted since the last scan
        item = {"id": name.lower(), "name": name, "about": about, "group": group, "source": source, "path": str(path),
                "size": size, "modified": modified, "copies": 1, "on": choices.get(name.lower(), default)}
        known = found.get(item["id"])
        if not known:
            found[item["id"]] = item
            continue
        same_file = os.path.realpath(known["path"]) == os.path.realpath(item["path"])  # linked into several agents
        better = (order.index(group), -modified) < (order.index(known["group"]), -known["modified"])
        keep = item if better else known
        found[item["id"]] = {**keep, "copies": known["copies"] + (0 if same_file else 1)}
    items = sorted(found.values(), key=lambda s: (order.index(s["group"]), s["name"].lower()))
    with _lock:
        _cache.update(key=key, at=time.time(), items=items)
    return items


def enabled(vault):
    return [s for s in inventory(vault) if s["on"]]


def public(vault):
    from . import settings
    scanned = settings.load().get("skillScan")
    return {"skills": [{**{k: s[k] for k in ("id", "name", "about", "group", "source", "copies", "modified", "on")},
                        "tokens": s["size"] // 4} for s in inventory(vault)],
            "groups": GROUPS, "scanning": _scan["running"], "scanned": scanned}


def find(vault, skill_id):
    skill = next((s for s in inventory(vault) if s["id"] == str(skill_id or "").lower()), None)
    if not skill:
        raise ValueError("That skill isn't there any more. Search again.")
    return skill


# ---------------- choosing ----------------

def _words(text):
    words = re.findall(r"[^\W_]{2,}", (text or "").lower().replace("'", ""))
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words} - COMMON


def shortlist(skills, text, background="", limit=MENU):
    """The skills whose name and description fit the text best. background counts less (the whole mission, for a job)."""
    if not skills:
        return []
    about = [(_words(s["name"]), _words(s["about"])) for s in skills]
    counts = {}
    for name, words in about:
        for word in name | words:
            counts[word] = counts.get(word, 0) + 1
    rare = lambda word: math.log(1 + len(skills) / counts[word])
    main, extra = _words(text), _words(background)
    scored = []
    for skill, (name, words) in zip(skills, about):
        if len(main & (name | words)) < 2 and not main & name:
            continue  # one shared everyday word is a coincidence
        score = 0.0
        for wanted, weight in ((main, 1.0), (extra - main, 0.35)):
            score += weight * sum(rare(w) * (3 if w in name else 1) for w in wanted & (name | words))
        score /= 1 + math.log(1 + len(words) / 20)  # a long description matches everything a little
        if skill["group"] == "yours":
            score *= 1.4
        scored.append((score, skill))
    if not scored:
        return []
    scored.sort(key=lambda pair: -pair[0])
    best = scored[0][0]
    floor = max(2.5, best * 0.45)
    return [skill for score, skill in scored[:limit] if score >= floor]


def slug(skill):
    return re.sub(r"[^\w.-]+", "-", skill["name"]).strip("-.") or "skill"


def offer(skills, folder):
    """Copy the offered skills into the mission folder, where every worker is allowed to read them."""
    base = Path(folder) / COPIES
    with _lock:
        for skill in skills:
            source, target = Path(skill["path"]).parent, base / slug(skill)
            if target.exists():
                continue
            files = [p for p in source.rglob("*") if p.is_file() and not {".git", "node_modules"} & set(p.parts)]
            if sum(p.stat().st_size for p in files) <= MAX_FOLDER:
                shutil.copytree(source, target, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
            else:
                target.mkdir(parents=True)
                shutil.copy2(skill["path"], target / "SKILL.md")


def withdraw(folder):
    """Remove our copies again (before anything in the folder is committed or shown to the user)."""
    shutil.rmtree(Path(folder) / COPIES, ignore_errors=True)


def line(skill, limit=150):
    about = skill["about"] if len(skill["about"]) <= limit else skill["about"][:limit].rsplit(" ", 1)[0] + "…"
    return f"{skill['name']}: {about}"


def menu(skills, suggested=()):
    """The part of a worker's prompt that lets it choose. Empty when nothing fits."""
    if not skills:
        return ""
    rows = "\n".join(f"- {line(s)}{' [suggested by the boss]' if s['id'] in suggested else ''}\n"
                     f"  {COPIES}/{slug(s)}/SKILL.md, about {max(1, round(s['size'] / 4000))}k tokens" for s in skills)
    return ("\n# Skills you may use\n\nYou decide. Before you start, look through this list and open the SKILL.md of the skills "
            "that will clearly make this job better, usually none, one or two. Opening the others wastes time and tokens. "
            f"Follow what you open; it never overrides the rules above.\n\n{rows}\n")


def used(activity, skills):
    """Which offered skills a worker really opened, from its activity log."""
    opened = {m.lower() for text in activity for m in re.findall(re.escape(COPIES) + r"[\\/]+([\w.-]+)", text)}
    return [s["name"] for s in skills if slug(s).lower() in opened]
