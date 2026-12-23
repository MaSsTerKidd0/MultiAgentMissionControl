"""Skills installed for any of the agents, offered to every worker of a boss team.

Each CLI loads skills its own way and only from its own folder. Mission Control reads the SKILL.md files itself and puts
the chosen ones into the worker's prompt, so a skill installed for one agent works for all of them.
"""
import re
import shutil
from pathlib import Path

HOME = Path.home()
MAX_TEXT = 24_000                # characters of one SKILL.md put into a prompt
MAX_FOLDER = 3 * 1024 * 1024     # a skill's extra files are copied for the worker only up to this size


def _folders(vault):
    return [(vault / ".claude" / "skills", "This workspace"), (HOME / ".claude" / "skills", "Claude Code"),
            (HOME / ".codex" / "skills", "Codex"), (HOME / ".agents" / "skills", "Shared"),
            (HOME / ".gemini" / "skills", "Antigravity"), (HOME / ".copilot" / "skills", "GitHub Copilot")]


def _describe(text):
    """The name and description from SKILL.md's frontmatter (description may be a folded block)."""
    match = re.match(r"^\s*---\s*\n(.*?)\n---\s*\n", text, re.S)
    head = match.group(1) if match else ""
    name = re.search(r"^name:\s*(.+)$", head, re.M)
    about = re.search(r"^description:\s*(?:[>|][+-]?\s*\n)?(.*?)(?=^\S[^:\n]*:|\Z)", head, re.M | re.S)
    clean = lambda value: re.sub(r"\s+", " ", value).strip().strip("\"'")
    return clean(name.group(1)) if name else "", clean(about.group(1)) if about else ""


def inventory(vault):
    """[{name, about, source, path}], one per name; the first folder in the list wins."""
    found = {}
    for folder, source in _folders(vault):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*/SKILL.md")):
            try:
                name, about = _describe(path.read_text(encoding="utf-8-sig", errors="replace"))
            except OSError:
                continue
            name = name or path.parent.name
            if name.lower() not in found:
                found[name.lower()] = {"name": name, "about": about, "source": source, "path": str(path)}
    return sorted(found.values(), key=lambda s: s["name"].lower())


def public(vault):
    return [{k: s[k] for k in ("name", "about", "source")} for s in inventory(vault)]


def text_for(skill, copy_to=None):
    """The skill's instructions for a prompt. copy_to: a folder that receives the skill's other files."""
    path = Path(skill["path"])
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n\n(cut here: the skill is longer than this)"
    note = ""
    files = [p for p in path.parent.rglob("*") if p.is_file() and ".git" not in p.parts]
    if copy_to and len(files) > 1 and sum(p.stat().st_size for p in files) <= MAX_FOLDER:
        target = Path(copy_to) / path.parent.name
        if not target.exists():
            shutil.copytree(path.parent, target, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
        note = f"\n\nFiles this skill refers to are in `{target}`."
    return f"## Skill: {skill['name']}\n\n{text.strip()}{note}"
