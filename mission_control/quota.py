"""Plan limits for each agent's subscription, as each CLI reports them.

- Antigravity: `agy usage` (percent remaining per model family, 5-hour and weekly windows).
- Codex: the newest `rate_limits` snapshot in ~/.codex/sessions (percent used, 5-hour and weekly windows).
- Claude Code: the `rate_limit_event` of the latest Mission Control run (status and reset time; no percentage).
"""
import json
import time
from pathlib import Path

from . import core

_claude_last = {}


def remember_claude(event):
    info = event.get("rate_limit_info") or {}
    _claude_last.update({"status": info.get("status"), "type": info.get("rateLimitType"),
                         "resetsAt": info.get("resetsAt"), "seen": time.time()})


def _window_label(minutes):
    if not minutes:
        return "Window"
    return "5-hour" if minutes == 300 else "Weekly" if minutes in (10080, 10_080) else f"{minutes // 60}-hour"


def antigravity():
    exe = core.agent_executable("agy")
    if not exe:
        return None
    rows = []
    for line in core._quick([exe, "usage"], 30).splitlines():
        bits = [b.strip() for b in line.split("\t")]
        if len(bits) >= 3 and bits[2].endswith("%"):
            try:
                remaining = float(bits[2].rstrip("%"))
            except ValueError:
                continue
            window = "Weekly" if "weekly" in bits[1].lower() else "5-hour" if "five" in bits[1].lower() else bits[1]
            rows.append({"group": bits[0], "window": window, "used": round(100 - remaining, 1),
                         "resets": bits[3] if len(bits) > 3 and bits[3] else None})
    return {"agent": "antigravity", "source": "agy usage", "asOf": time.time(), "limits": rows}


def codex():
    folder = Path.home() / ".codex" / "sessions"
    if not folder.is_dir():
        return None
    files = sorted(folder.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:8]
    best = None
    for path in files:
        try:
            with path.open("rb") as handle:
                handle.seek(0, 2)
                size = handle.tell()
                handle.seek(max(0, size - 400_000))
                tail = handle.read().decode("utf-8", "replace")
        except OSError:
            continue
        for line in reversed(tail.splitlines()):
            if '"rate_limits"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            limits = (event.get("payload") or {}).get("rate_limits") or {}
            stamp = event.get("timestamp") or ""
            if limits and (best is None or stamp > best[0]):
                best = (stamp, limits)
            break
    if not best:
        return None
    stamp, limits = best
    rows = []
    for key in ("primary", "secondary"):
        window = limits.get(key) or {}
        if window.get("used_percent") is not None:
            resets = window.get("resets_at")
            expired = bool(resets and resets < time.time())  # the window rolled over since Codex last reported
            rows.append({"group": "Codex", "window": _window_label(window.get("window_minutes")),
                         "used": 0.0 if expired else float(window["used_percent"]), "reset": expired,
                         "resets": None if expired or not resets else
                         time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(resets))})
    return {"agent": "codex", "source": "last Codex session", "asOf": stamp, "limits": rows}


def claude():
    if not _claude_last:
        return {"agent": "claude", "source": "Claude Code", "asOf": None, "limits": [],
                "note": "Shown after the next mission that uses Claude Code."}
    resets = _claude_last.get("resetsAt")
    return {"agent": "claude", "source": "last Claude Code run", "asOf": _claude_last["seen"],
            "limits": [{"group": "Claude", "window": "5-hour" if _claude_last.get("type") == "five_hour"
                        else (_claude_last.get("type") or "Window"), "used": None,
                        "status": _claude_last.get("status"),
                        "resets": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(resets)) if resets else None}]}


def snapshot():
    result = {}
    for name, reader in (("codex", codex), ("claude", claude), ("antigravity", antigravity)):
        try:
            result[name] = reader()
        except Exception as exc:  # a CLI hiccup should not break the page
            result[name] = {"agent": name, "limits": [], "note": f"Could not read limits: {exc}"}
    return result
