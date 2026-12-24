"""Image generation through Antigravity's built-in image tool (Nano Banana), signed in with the user's Google account.

Antigravity saves generated images in its own "brain" folder; we pick up the new files and copy them into the
vault's Images/ folder, with a small index for the gallery.
"""
import datetime as dt
import hashlib
import json
import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path

from mission_photos import run_antigravity_images

from . import core

BRAIN = Path.home() / ".gemini" / "antigravity-cli" / "brain"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
ASPECTS = {"square": "1:1 square", "landscape": "16:9 landscape", "portrait": "9:16 portrait",
           "photo": "4:3 landscape", "tall": "3:4 portrait"}
PROMPT = (
    "Use your image generation tool to create {count} image(s) for the request below{aspect}. "
    "{refs}Do not write code, edit files or run commands. When finished, reply with one short line per image "
    "describing it.\n\n# Request\n\n{prompt}"
)
_lock = threading.Lock()


def _index_path(vault):
    return vault / ".mission-control" / "images.json"


def gallery(vault):
    try:
        items = json.loads(_index_path(vault).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [i for i in items if (vault / i["file"]).is_file()]


def _save_index(vault, items):
    path = _index_path(vault)
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def delete(vault, file):
    items = gallery(vault)
    keep = [i for i in items if i["file"] != file]
    if len(keep) == len(items):
        raise ValueError("Image not found.")
    target = (vault / file).resolve()
    if target.is_relative_to((vault / "Images").resolve()) and target.is_file():
        target.unlink()
    _save_index(vault, keep)
    return keep


def _snapshot():
    """Images in Antigravity's brain folder, skipping its internal log copies (.system_generated)."""
    if not BRAIN.is_dir():
        return {}
    return {str(p): p.stat().st_mtime for p in BRAIN.rglob("*")
            if p.suffix.lower() in IMAGE_EXT and not any(part.startswith(".") for part in p.relative_to(BRAIN).parts)}


class ImageJob:
    """One generation request. Publishes 'image' events through the broker."""

    def __init__(self, broker, vault, prompt, count=1, aspect="square", model=None, photos=()):
        self.id = uuid.uuid4().hex[:8]
        self.broker, self.vault = broker, vault
        self.prompt, self.count, self.aspect, self.model = prompt, max(1, min(int(count or 1), 4)), aspect, model
        self.photos = tuple(photos)
        self.stop = threading.Event()
        self.state, self.text, self.activity, self.usage, self.images, self.error = "running", "", [], None, [], None
        self.started = time.time()

    def snapshot(self):
        return {"id": self.id, "state": self.state, "prompt": self.prompt, "count": self.count, "aspect": self.aspect,
                "text": self.text, "activity": self.activity[-30:], "usage": self.usage, "images": self.images,
                "error": self.error, "started": self.started}

    def publish(self):
        self.broker.publish({"type": "image", "job": self.snapshot()})

    def start(self):
        threading.Thread(target=self.work, daemon=True).start()
        self.publish()

    def work(self):
        executable = core.agent_executable("agy")
        if not executable:
            self.state, self.error = "failed", "Antigravity (agy) is not installed."
            return self.publish()
        with _lock:  # one job at a time, so new files in the brain folder belong to this job
            before = _snapshot()
            aspect = f" in {ASPECTS[self.aspect]} format" if self.aspect in ASPECTS else ""
            refs = "Use the attached image(s) as the reference to edit or restyle. " if self.photos else ""
            payload = PROMPT.format(count=self.count, aspect=aspect, refs=refs, prompt=self.prompt)

            def on_text(chunk):
                self.text += chunk
                self.publish()

            def on_activity(line):
                if line and line.strip():
                    self.activity.append(line.strip()[:300])
                    self.publish()

            def on_usage(u):
                self.usage = core.usage(
                    (u.get("inputTokens") or 0) + (u.get("cachedReadTokens") or 0) + (u.get("cachedWriteTokens") or 0),
                    u.get("outputTokens"), u.get("cachedReadTokens"), u.get("thoughtTokens"), model=self.model)

            try:
                with tempfile.TemporaryDirectory(prefix="mc-image-") as cwd:
                    status, reply = run_antigravity_images(executable, cwd, payload, self.photos, self.stop, 600,
                                                           on_text=on_text, model=self.model or None,
                                                           on_activity=on_activity, on_usage=on_usage, mode="default")
            except Exception as exc:
                status, reply = "Failed", f"{type(exc).__name__}: {exc}"
            after = _snapshot()
            new = sorted((p for p, m in after.items() if before.get(p) != m and m >= self.started - 2),
                         key=lambda p: after[p])
        self.text = reply if status == "Done" else self.text
        saved = self.collect(new)
        if saved:
            self.state = "done"
        elif status == "Stopped":
            self.state = "stopped"
        else:
            self.state = "failed"
            self.error = reply if status != "Done" else f"No image was made. Antigravity said: {reply.strip()[:500]}"
        self.publish()

    def collect(self, paths):
        folder = self.vault / "Images"
        folder.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H%M%S")
        slug = re.sub(r"[^\w-]+", "-", self.prompt.lower()).strip("-")[:40] or "image"
        items = gallery(self.vault)
        unique, seen = [], set()
        for source in paths:  # the same picture can appear twice; keep one copy
            digest = hashlib.sha1(Path(source).read_bytes()).hexdigest()
            if digest not in seen:
                seen.add(digest)
                unique.append(source)
        paths = unique
        for index, source in enumerate(paths, start=1):
            source = Path(source)
            target = folder / f"{stamp} {slug}{f'-{index}' if len(paths) > 1 else ''}{source.suffix.lower()}"
            shutil.copy2(source, target)
            entry = {"file": target.relative_to(self.vault).as_posix(), "prompt": self.prompt, "aspect": self.aspect,
                     "model": self.model or "Nano Banana (Antigravity)", "date": dt.datetime.now().isoformat(timespec="seconds"),
                     "job": self.id, "usage": self.usage}
            items.insert(0, entry)
            self.images.append(entry)
        if paths:
            _save_index(self.vault, items)
        return self.images
