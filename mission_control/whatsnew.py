"""The "What's new" window: shown once after an update, from the release notes that ship with the app."""
import re

from . import __version__, paths, settings
from .update import PAGE, numbers

FOLDER = paths.CODE / "docs" / "releases"
KEEP = re.compile(r"^(new|fixed|changed|better|what it can do)\b", re.I)  # the rest is about downloading and installing


def _short(text):
    """The opening line and the sections about the app itself, without the title."""
    parts = re.split(r"^##\s+(.+?)\s*$", re.sub(r"^#\s.*$", "", text, count=1, flags=re.M), flags=re.M)
    intro = parts[0].strip().split("\n\n")[0]
    sections = [f"## {title}\n\n{body.strip()}" for title, body in zip(parts[1::2], parts[2::2]) if KEEP.match(title)]
    return "\n\n".join([intro, *sections]).strip()


def releases():
    """Every version that has notes, newest first."""
    found = []
    for path in FOLDER.glob("v*.md"):
        version = numbers(path.stem)
        if version and version <= numbers(__version__):
            found.append((version, {"version": path.stem[1:], "text": _short(path.read_text(encoding="utf-8")), "page": f"{PAGE}/tag/{path.stem}"}))
    return [item for _, item in sorted(found, key=lambda pair: pair[0], reverse=True)]


def start():
    """Called before anything is saved: somebody who just installed the app has nothing to catch up on."""
    if not settings.FILE.exists():
        settings.set_seen_version(__version__)


def status():
    seen, notes = settings.load().get("seenVersion"), releases()
    if seen is None:  # used the app before this window existed
        new = notes[:1] if notes and notes[0]["version"] == __version__ else []
    else:
        new = [n for n in notes if numbers(n["version"]) > (numbers(seen) or (0, 0, 0))]
    return {"current": __version__, "new": [n["version"] for n in new], "releases": notes}
