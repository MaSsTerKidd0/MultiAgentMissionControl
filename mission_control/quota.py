"""How much of each agent's plan is left, asked from each CLI itself. None of these questions uses tokens.

- Antigravity: `agy usage` (percent remaining per model family, 5-hour and weekly windows).
- Codex: `codex app-server`, method `account/rateLimits/read`. If that fails, the newest `rate_limits` snapshot in
  ~/.codex/sessions, which can be days old.
- Claude Code: `claude -p /usage`. If that fails, the `rate_limit_event` of the latest run (no percentage).
- GitHub Copilot: its server mode, method `account.getQuota` (premium requests per month).

The CLIs answer with their own sign-in; no token is read here. Answers are kept with their age, because asking takes
2 to 20 seconds.
"""
import datetime as dt
import json
import re
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import core

FLOOR = 10                       # percent: a worker with less left gets no new jobs, unless the user sets another number
LOW = 25                         # percent: below this the boss is told to give small jobs only
PAGE_AGE = {"claude": 900}       # seconds an answer is good enough for the screen; Claude Code is the slow one
_claude_last, _claude_ask = {}, True
_cache, _locks = {}, {a: threading.Lock() for a in core.AGENTS}


def remember_claude(event):
    info = event.get("rate_limit_info") or {}
    _claude_last.update({"status": info.get("status"), "type": info.get("rateLimitType"), "resetsAt": info.get("resetsAt"),
                         "extra": info.get("overageStatus") == "allowed", "seen": time.time()})


def _window_label(minutes):
    if not minutes:
        return "Window"
    return {300: "5-hour", 10_080: "Weekly"}.get(minutes) or (f"{minutes // 1440}-day" if minutes % 1440 == 0 else f"{minutes // 60}-hour")


def _epoch(iso):
    try:
        return dt.datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


def _row(group, window, used, resets_at=None, models=None):
    """models: parts of model names this limit is for; None means every model of the agent."""
    return {"group": group, "window": window, "used": None if used is None else round(float(used), 1),
            "resetsAt": resets_at, "models": models}


def _ask(command, messages, framed=False, timeout=25):
    """Send JSON-RPC messages to a CLI's server mode and return the answer to the last one. framed: with length headers."""
    wanted = messages[-1]["id"]
    with tempfile.TemporaryDirectory(prefix="mission-limits-", ignore_cleanup_errors=True) as cwd:
        process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, creationflags=core.NO_WINDOW)
        timer = threading.Timer(timeout, process.kill)
        timer.start()

        def send(message):
            data = json.dumps({"jsonrpc": "2.0", **message}).encode()
            process.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data if framed else data + b"\n")
            process.stdin.flush()

        def answers():
            size = 0
            for line in iter(process.stdout.readline, b""):
                if not framed:
                    if line.strip():
                        yield json.loads(line)
                elif line.lower().startswith(b"content-length:"):
                    size = int(line.split(b":")[1])
                elif not line.strip() and size:
                    yield json.loads(process.stdout.read(size))
                    size = 0

        try:
            waiting = list(messages)
            while waiting:  # send up to the next question, then wait for its answer
                message = waiting.pop(0)
                send(message)
                if "id" not in message:
                    continue
                answer = next((a for a in answers() if a.get("id") == message["id"] and "method" not in a), None)
                if answer is None or "result" not in answer:
                    return None
                if message["id"] == wanted:
                    return answer["result"]
        except (OSError, ValueError):
            return None
        finally:
            timer.cancel()
            process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()


# ---------------- one reader per agent ----------------

def _antigravity(exe):
    rows = []
    for line in core._quick([exe, "usage"], 30).splitlines():
        bits = [b.strip() for b in line.split("\t")]
        if len(bits) >= 3 and re.fullmatch(r"[\d.]+%", bits[2]):
            window = "Weekly" if "weekly" in bits[1].lower() else "5-hour" if "five" in bits[1].lower() else bits[1]
            words = [w for w in re.findall(r"[a-z0-9]+", bits[0].lower()) if w not in ("models", "model", "and")]
            rows.append(_row(bits[0], window, 100 - float(bits[2][:-1]), _epoch(bits[3]) if len(bits) > 3 else None, words))
    return {"source": "agy usage", "asOf": time.time(), "limits": rows}


def _codex(exe):
    result = _ask([exe, "app-server"], [
        {"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "mission_control", "title": "Mission Control", "version": "1"}}},
        {"method": "initialized", "params": {}}, {"id": 1, "method": "account/rateLimits/read"}]) or {}
    main = result.get("rateLimits") or {}
    rows = []
    for limits in [main, *(v for k, v in (result.get("rateLimitsByLimitId") or {}).items() if k != main.get("limitId"))]:
        name = limits.get("limitName") if limits is not main else None
        for window in (limits.get("primary"), limits.get("secondary")):
            if window and window.get("usedPercent") is not None and (limits is main or name):
                rows.append(_row(name or "Codex", _window_label(window.get("windowDurationMins")), window["usedPercent"],
                                 window.get("resetsAt"), [name.lower()] if name else None))
    return {"source": "Codex", "asOf": time.time(), "limits": rows} if rows else _codex_sessions()


def _codex_sessions():
    folder = Path.home() / ".codex" / "sessions"
    files = sorted(folder.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:8] if folder.is_dir() else []
    best = None
    for path in files:
        try:
            with path.open("rb") as handle:
                handle.seek(0, 2)
                handle.seek(max(0, handle.tell() - 400_000))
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
            limits, stamp = (event.get("payload") or {}).get("rate_limits") or {}, event.get("timestamp") or ""
            if limits and (best is None or stamp > best[0]):
                best = (stamp, limits)
            break
    if not best:
        return None
    windows = [w for w in (best[1].get("primary"), best[1].get("secondary")) if w and w.get("used_percent") is not None]
    return {"source": "last Codex session", "asOf": _epoch(best[0]), "old": True, "limits": [
        _row("Codex", _window_label(w.get("window_minutes")), w["used_percent"], w.get("resets_at")) for w in windows]}


def _claude_reset(text):
    """'Dec 26, 2:30pm', 'Jan 1, 2027, 1pm' or '2:30pm', in this PC's own time zone."""
    text, now = re.sub(r"\s*\(.*\)\s*$", "", text).strip(), dt.datetime.now()
    for form in ("%b %d, %Y, %I:%M%p", "%b %d, %Y, %I%p", "%b %d, %I:%M%p", "%b %d, %I%p", "%I:%M%p", "%I%p"):
        year = "" if "%Y" in form else f"{now.year} "  # with a year, so 29 February can be read
        try:
            when = dt.datetime.strptime(year + text, ("" if "%Y" in form else "%Y ") + form)
        except ValueError:
            continue
        if "%d" not in form:
            when = when.replace(month=now.month, day=now.day)
            when += dt.timedelta(days=when < now)
        elif "%Y" not in form and when < now - dt.timedelta(days=180):
            when = when.replace(year=now.year + 1)
        return when.timestamp()
    return None


def _claude_rows(text):
    rows = []
    for kind, scope, used, rest in re.findall(r"^Current (session|week)(?: \(([^)]+)\))?: ([\d.]+)% used(.*)$", text, re.M):
        everything = not scope or "all" in scope.lower()
        words = [] if everything else [w for w in re.findall(r"[a-z]+", scope.lower()) if w not in ("only", "models", "model")]
        resets = re.search(r"resets (.+)$", rest)
        rows.append(_row("Claude" if everything else f"Claude {scope}", "5-hour" if kind == "session" else "Weekly", used,
                         _claude_reset(resets[1]) if resets else None, None if everything else words))
    return rows


def _claude(exe):
    global _claude_ask
    if _claude_ask:
        with tempfile.TemporaryDirectory(prefix="mission-limits-", ignore_cleanup_errors=True) as cwd:
            try:
                out = subprocess.run([exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--tools", "",
                                      "--strict-mcp-config", "--max-budget-usd", "0.01"], cwd=cwd, stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                                     creationflags=core.NO_WINDOW).stdout
                answer = json.loads(out)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                answer = {}
        if answer.get("num_turns") or answer.get("total_cost_usd"):
            _claude_ask = False  # a version that sent it to the model as a message: never ask that way again
        rows = _claude_rows(str(answer.get("result") or ""))
        if rows:
            return {"source": "Claude Code", "asOf": time.time(), "limits": rows}
    if not _claude_last:
        return None
    window = {"five_hour": "5-hour", "seven_day": "Weekly"}.get(_claude_last["type"], _claude_last["type"] or "Window")
    row = _row("Claude", window, None, _claude_last["resetsAt"])
    return {"source": "last Claude Code run", "asOf": _claude_last["seen"], "old": True,
            "limits": [{**row, "status": "allowed" if _claude_last["extra"] else _claude_last["status"]}]}


def _copilot(exe):
    result = _ask([exe, "--headless", "--no-auto-update", "--stdio"],
                  [{"id": 1, "method": "account.getQuota", "params": {}}], framed=True) or {}
    plan = (result.get("quotaSnapshots") or {}).get("premium_interactions") or {}
    if plan.get("isUnlimitedEntitlement") or plan.get("remainingPercentage") is None:
        return None
    used = 0 if plan.get("overageAllowedWithExhaustedQuota") else 100 - plan["remainingPercentage"]
    return {"source": "Copilot", "asOf": time.time(),
            "limits": [_row("Premium requests", "Monthly", max(0, used), _epoch(plan.get("resetDate")))]}


READERS = {"codex": _codex, "claude": _claude, "antigravity": _antigravity, "copilot": _copilot}


# ---------------- what the app uses ----------------

def get(agent, max_age=300):
    """This agent's limits, asked again when the last answer is older than max_age seconds. Never raises."""
    with _locks[agent]:  # a second caller waits and gets the same answer
        kept = _cache.get(agent)
        if not kept or time.time() - kept["checked"] >= max_age:
            exe, fresh, note = core.agent_executable(core.AGENTS[agent]["command"]), None, "It doesn't say how much is left."
            try:
                fresh = READERS[agent](exe) if exe else None
            except Exception as exc:  # a CLI hiccup must not break the page or a mission
                note = f"Could not read limits: {exc}"
            if not (fresh and fresh["limits"]):  # keep the last good answer, with its own age
                fresh = {**kept, "old": True} if kept and kept["limits"] else {"source": "", "asOf": None, "limits": [], "note": note}
            _cache[agent] = {**fresh, "agent": agent, "checked": time.time()}
        return _now(_cache[agent])


def _now(data):
    """A window that rolled over since the answer is full again. "tight" is the limit that ends work first."""
    data = {**data, "limits": [{**row, "used": None if row["used"] is None else 0.0, "status": "allowed", "resetsAt": None, "reset": True}
                               if row["resetsAt"] and row["resetsAt"] < time.time() else dict(row) for row in data["limits"]]}
    return {**data, "tight": tightest(data)}


def known():
    return {agent: _now(data) for agent, data in dict(_cache).items()}


def snapshot(max_age=None, agents=None):
    """Every agent's limits, asked side by side."""
    agents = list(agents if agents is not None else READERS)
    if not agents:
        return {}
    with ThreadPoolExecutor(max_workers=len(agents)) as pool:
        ages = [PAGE_AGE.get(a, 120) if max_age is None else max_age for a in agents]
        return dict(zip(agents, pool.map(get, agents, ages)))


def tightest(data, model=""):
    """The limit that ends work with this model first: {"left", "window", "resetsAt", ...}, or None when it isn't known."""
    model = (model or ("gemini" if (data or {}).get("agent") == "antigravity" else "")).lower()
    rows = [r for r in (data or {}).get("limits", ()) if r["models"] is None or any(m in model for m in r["models"])]
    left = [{**r, "left": 0.0 if r["used"] is None else max(0.0, round(100 - r["used"], 1))} for r in rows
            if r["used"] is not None or r.get("status") == "rejected"]
    return min(left, key=lambda r: r["left"]) if left else None


def ago(seconds):
    return "less than a minute" if seconds < 60 else f"{seconds / 60:.0f} min" if seconds < 5400 else \
        f"{seconds / 3600:.0f} h" if seconds < 172_800 else f"{seconds / 86400:.0f} days"


def describe(data):
    """One line for the boss, such as '62% of the 5-hour limit left (resets in 2 h), 87% of the weekly limit left'."""
    rows = [r for r in (data or {}).get("limits", ()) if r["used"] is not None]
    several = len({r["group"] for r in rows}) > 1
    parts = [f"{r['group'] + ': ' if several else ''}{100 - r['used']:.0f}% of the {r['window'].lower()} limit left"
             + (f" (resets in {ago(r['resetsAt'] - time.time())})" if r["resetsAt"] else "") for r in rows]
    age = time.time() - data["asOf"] if parts and data.get("asOf") else 0
    return ", ".join(parts) + (f" (told {ago(age)} ago)" if age > 900 else "")
