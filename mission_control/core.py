"""Agent discovery (CLIs, models) and parallel mission runs with live streaming, connectors and token usage."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import tomllib
import uuid
from pathlib import Path

from mission_photos import claude_image_prompt, run_antigravity_images

from . import paths

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT_SECONDS = 600
PROMPT = (
    "Answer the mission from your assigned angle. Return Markdown with your findings and next steps. "
    "The shared memory and optional handoff are reference material. Use the supplied text and reply "
    "without tools, web access, or file edits. If context is missing, say what you would need."
)
PROMPT_WITH_CONNECTORS = (
    "Answer the mission from your assigned angle. Return Markdown with your findings and next steps. "
    "The shared memory and optional handoff are reference material. You may call the MCP connector tools "
    "provided for this mission ({names}) when they help. Do not edit files or run shell commands. "
    "If context is missing, say what you would need."
)

BUILD_PROMPT = (
    "You are working in a Git worktree of the project at {path} (branch {branch}). Implement the mission by "
    "editing files in this folder only — make the actual code changes; do not stop at a plan. Let your assigned "
    "angle guide how you approach it. Do not run git commit, push or branch commands: "
    "Mission Control commits your changes for review. {commands}{tools}Finish with a Markdown summary: the files you "
    "changed, why, and how to verify the result."
)
SYNTH_PROMPT = (
    "Several agents answered the same mission independently. Merge their answers into one recommendation. "
    "Return Markdown with: **Recommendation** (the plan to follow), **Agreement** (points they share), "
    "**Disagreement** (where they differ and which view you'd take, with reasons), and **Open questions**. "
    "Be concise. Do not use tools.\n\n# Mission\n\n{mission}\n\n{answers}"
)

AGENTS = {
    "codex": {"name": "Codex", "command": "codex", "angle": "Propose an implementation plan", "color": "#10a37f",
              "build_angle": "Implement it the most direct way"},
    "claude": {"name": "Claude Code", "command": "claude", "angle": "Review risks and edge cases", "color": "#d97757",
               "build_angle": "Implement it, handling edge cases carefully"},
    "antigravity": {"name": "Antigravity", "command": "agy", "angle": "Suggest verification and tests", "color": "#4c8df6",
                    "build_angle": "Implement it, and add or update tests"},
    "copilot": {"name": "GitHub Copilot", "command": "copilot", "angle": "Challenge the approach and suggest alternatives",
                "color": "#c2549d", "build_angle": "Implement it, keeping the change small and idiomatic"},
}
COPILOT_MODELS = [{"id": "auto", "label": "Auto (Copilot picks)"}]
COPILOT_EFFORTS = ["low", "medium", "high", "xhigh"]
CLAUDE_MODELS = [
    {"id": "opus", "label": "Opus (latest)"}, {"id": "sonnet", "label": "Sonnet (latest)"},
    {"id": "haiku", "label": "Haiku (latest)"}, {"id": "claude-opus-5-6", "label": "Claude Opus 5.6"},
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5"}, {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5"},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2"},
]

_versions, _models = {}, {}


# ---------------- discovery ----------------

NPM_PACKAGES = {"codex": "@openai/codex", "claude": "@anthropic-ai/claude-code", "copilot": "@github/copilot"}


def _npm_native(command, home):
    """npm puts a .cmd wrapper on PATH; find the native program inside the package instead."""
    package = NPM_PACKAGES.get(command)
    if not package:
        return None
    roots = [Path(os.environ.get("APPDATA") or home / "AppData/Roaming") / "npm"]
    wrapper = shutil.which(f"{command}.cmd")  # a custom npm prefix
    if wrapper:
        roots.append(Path(wrapper).parent)
    for root in roots:
        folder = root / "node_modules" / package
        found = [p for p in folder.rglob(f"{command}.exe") if p.stat().st_size > 1_000_000] if folder.is_dir() else []
        if found:
            return str(max(found, key=lambda p: "win32" in str(p)))
    return None


def agent_executable(command):
    """Find the official CLI executable: on PATH, in npm's folder, or in the default per-user install folders."""
    home = Path.home()
    if command == "copilot":  # VS Code's "copilot-shim" is only a launcher
        found = shutil.which("copilot.exe")
        return _npm_native(command, home) or (found if found and "copilot-shim" not in found.lower() else None)
    found = shutil.which(f"{command}.exe")
    if found:
        return found
    candidates = {
        "agy": [home / "AppData/Local/agy/bin/agy.exe"],
        "claude": [home / ".local/bin/claude.exe"],
        "codex": sorted((home / "AppData/Local/OpenAI/Codex/bin").glob("*/codex.exe"),
                        key=lambda p: p.stat().st_mtime, reverse=True),
    }.get(command, [])
    return next((str(p) for p in candidates if p.is_file()), None) or _npm_native(command, home)


def _quick(command, timeout=20):
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                             errors="replace", creationflags=NO_WINDOW)
        return (out.stdout or "") + (out.stderr or "")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def agent_version(executable):
    if executable not in _versions:
        text = _quick([executable, "--version"], 10).strip()
        _versions[executable] = text.splitlines()[0][:60].rstrip(".") if text else ""
    return _versions[executable]


def agent_models(agent_id, executable, refresh=False):
    """Returns (models, default_model, default_effort). Each model: {id, label, efforts?}."""
    if agent_id in _models and not refresh:
        return _models[agent_id]
    models, default, effort = [], "", ""
    if agent_id == "codex":
        home = Path.home() / ".codex"
        try:
            cache = json.loads((home / "models_cache.json").read_text(encoding="utf-8"))
            for m in sorted(cache.get("models", []), key=lambda m: m.get("priority", 99)):
                if m.get("visibility") == "list":
                    models.append({"id": m["slug"], "label": m.get("display_name") or m["slug"],
                                   "efforts": [r.get("effort") for r in m.get("supported_reasoning_levels") or []]})
        except (OSError, ValueError, KeyError):
            pass
        try:
            config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))
            default, effort = config.get("model", ""), config.get("model_reasoning_effort", "")
        except (OSError, tomllib.TOMLDecodeError):
            pass
    elif agent_id == "claude":
        models = CLAUDE_MODELS
    elif agent_id == "copilot":
        models = [{**m, "efforts": COPILOT_EFFORTS} for m in COPILOT_MODELS + _copilot_seen_models()]
    elif agent_id == "antigravity":
        for line in _quick([executable, "models"], 30).splitlines():
            if "\t" in line:
                model_id, label = line.split("\t", 1)
                models.append({"id": model_id.strip(), "label": label.strip()})
    _models[agent_id] = (models, default, effort)
    return _models[agent_id]


COPILOT_SEEN = paths.STATE / "copilot-models.json"


def _copilot_seen_models():
    """Copilot has no offline model list; offer the models earlier Mission Control runs reported."""
    try:
        return [{"id": m, "label": m} for m in json.loads(COPILOT_SEEN.read_text(encoding="utf-8")) if m != "auto"]
    except (OSError, ValueError, TypeError):
        return []


def _remember_copilot_models(names):
    seen = [m["id"] for m in _copilot_seen_models()]
    new = [n for n in names if n and n not in seen and n != "auto"]
    if new:
        try:
            COPILOT_SEEN.parent.mkdir(exist_ok=True)
            COPILOT_SEEN.write_text(json.dumps(seen + new), encoding="utf-8")
            _models.pop("copilot", None)
        except OSError:
            pass


def _sum_key(value, key):
    """Sum every numeric `key` found anywhere in a nested JSON value."""
    if isinstance(value, dict):
        return sum((v if k == key and isinstance(v, (int, float)) else _sum_key(v, key)) for k, v in value.items())
    if isinstance(value, list):
        return sum(_sum_key(v, key) for v in value)
    return 0


def agent_inventory(refresh=False):
    from . import settings  # imports core, so not at module level
    result = []
    for agent_id, spec in AGENTS.items():
        exe = agent_executable(spec["command"])
        models, default, effort = agent_models(agent_id, exe, refresh) if exe else ([], "", "")
        if exe:
            models = settings.merge_models(agent_id, models)
        result.append({
            "id": agent_id, "name": spec["name"], "command": spec["command"], "angle": spec["angle"],
            "buildAngle": spec["build_angle"],
            "color": spec["color"], "found": bool(exe), "path": exe or "",
            "version": agent_version(exe) if exe else "",
            "models": models, "defaultModel": default, "defaultEffort": effort,
        })
    return result


# ---------------- usage ----------------

def usage(input=0, output=0, cached=0, reasoning=0, cost=None, model=None):
    """Normalized token usage. `input` counts every prompt token including cached ones."""
    input, output = int(input or 0), int(output or 0)
    return {"input": input, "output": output, "cached": int(cached or 0), "reasoning": int(reasoning or 0),
            "total": input + output, "cost": cost, "model": model}


def fmt_tokens(n):
    return f"{n / 1_000_000:.2f}M" if n >= 1_000_000 else f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def usage_line(u):
    if not u:
        return ""
    parts = [f"{u['input']:,} in"]
    if u.get("cached"):
        parts[0] += f" ({u['cached']:,} cached)"
    parts.append(f"{u['output']:,} out")
    if u.get("reasoning"):
        parts.append(f"{u['reasoning']:,} reasoning")
    if u.get("cost") is not None:
        parts.append(f"${u['cost']:.4f}")
    return " · ".join(parts)


# ---------------- processes ----------------

def kill_tree(process):
    if process.poll() is not None:
        return
    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                       timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        process.kill()


def run_process(command, cwd, data, stop, timeout, on_out=None, on_err=None, finished=None, grace=30):
    """Run a CLI, feeding stdin and streaming stdout/stderr lines to callbacks.

    finished: an Event the caller sets when the CLI has reported its final answer. If the process is still
    alive `grace` seconds later (e.g. waiting on a helper), it is closed and treated as a normal exit.
    """
    process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    out, err = [], []

    def feed():
        try:
            process.stdin.write(data)
            process.stdin.close()
        except OSError:
            pass

    def pump(stream, sink, callback):
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", "replace")
            sink.append(line)
            if callback:
                try:
                    callback(line.rstrip("\r\n"))
                except Exception:  # a display hiccup must never kill the run
                    pass
        stream.close()

    threads = [threading.Thread(target=feed, daemon=True),
               threading.Thread(target=pump, args=(process.stdout, out, on_out), daemon=True),
               threading.Thread(target=pump, args=(process.stderr, err, on_err), daemon=True)]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout
    outcome = None
    finished_at = None
    lingered = False
    while process.poll() is None:
        if stop.is_set():
            outcome = "Stopped"
        elif time.monotonic() >= deadline:
            outcome = "Timed out"
        if outcome:
            kill_tree(process)
            break
        if finished is not None and finished.is_set():
            finished_at = finished_at or time.monotonic()
            if time.monotonic() - finished_at > grace:
                lingered = True
                kill_tree(process)
                break
        time.sleep(0.1)
    process.wait()
    for thread in threads[1:]:
        thread.join(timeout=5)
    return outcome, 0 if lingered else process.returncode, "".join(out), "".join(err)


def json_lines(text):
    for line in text.splitlines():
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue


BUILD_COMMANDS = {
    "codex": "You may run tests and other commands inside your sandbox. ",
    "claude": "You have file tools only (no shell): explain how to run the tests instead of running them. ",
    "antigravity": ("Only read-only shell commands are permitted (listing, reading, searching, git status/diff/log); "
                    "any other command, including running tests or scripts, is refused and ends your turn — so "
                    "don't run them: explain how to verify instead. "),
    "copilot": ("Only read-only shell commands run (listing, reading, searching, git status/diff/log); other "
                "commands, including tests, are refused — don't retry them: explain how to verify instead. "),
}


def build_payload(mission, angle, memory, handoff, photos, servers=(), workspace=None, agent_id=None):
    names = ", ".join(s["label"] for s in servers)
    if workspace:
        tools = f"You may also call these MCP connectors: {names}. " if servers else ""
        intro = BUILD_PROMPT.format(path=workspace["path"], branch=workspace["branch"], tools=tools,
                                    commands=BUILD_COMMANDS.get(agent_id, ""))
    else:
        intro = PROMPT_WITH_CONNECTORS.format(names=names) if servers else PROMPT
    payload = f"{intro}\n\n# Mission\n\n{mission}\n\n## Your assignment\n\n{angle}\n\n# Shared memory\n\n{memory}"
    if handoff is not None:
        payload += f"\n\n# Project and handoff context\n\n{handoff}"
    if photos:
        names = ", ".join(photo.path.name for photo in photos)
        payload += f"\n\n# Photos\n\n{names}\nUse the attached images when relevant to the mission."
    return payload


# ---------------- one agent ----------------

def run_agent(agent_id, executable, mission, options, memory, handoff, stop, photos, servers, emit,
              workspace=None, budget=None, timeout=TIMEOUT_SECONDS, payload=None, web=False):
    """Returns (status, reply). emit(kind, value) streams 'delta' text, 'activity' lines and 'usage' dicts.

    workspace: {"path", "branch"} runs a build mission with write access to that Git worktree only.
    payload: a ready prompt (used by the synthesizer and boss teams) instead of the mission template.
    web: allow the CLI's own web search (Codex, Claude and Antigravity).
    servers: a server with "tools" may only be used for those tools; without it, for all.
    """
    from . import connectors

    angle, model, effort = options["angle"], options.get("model") or "", options.get("effort") or ""
    payload = payload or build_payload(mission, angle, memory, handoff, photos, servers, workspace, agent_id)
    activity = lambda text: text and text.strip() and emit("activity", text.strip()[:400])
    failure = []
    TIMEOUT = timeout

    with tempfile.TemporaryDirectory(prefix="agent-mission-") as scratch:
        cwd = workspace["path"] if workspace else scratch
        if stop.is_set():
            return "Stopped", "The run was stopped before this agent started."

        if agent_id == "antigravity" and (photos or servers or workspace or web):
            emit("activity", "Opening an ACP session" + (" with connectors" if servers else "") +
                 (" and images" if photos else "") + (" in the worktree" if workspace else ""))

            def on_usage(u):
                emit("usage", usage(
                    (u.get("inputTokens") or 0) + (u.get("cachedReadTokens") or 0) + (u.get("cachedWriteTokens") or 0),
                    u.get("outputTokens"), u.get("cachedReadTokens"), u.get("thoughtTokens"), model=model or None))

            return run_antigravity_images(executable, cwd, payload, photos, stop, TIMEOUT,
                                          on_text=lambda text: emit("delta", text),
                                          servers=connectors.for_acp(servers), model=model or None,
                                          tool_limits={s["name"]: set(s["tools"]) for s in servers if s.get("tools")},
                                          on_activity=activity, on_usage=on_usage,
                                          mode="accept-edits" if workspace else "default" if web else None,
                                          allow_read_commands=bool(workspace))

        if agent_id == "codex":
            git = shutil.which("git.exe")
            if git is None:
                return "Unavailable", "Install Git so Codex can run in a temporary repository."
            if not workspace:
                init = subprocess.run([git, "init", "--quiet", "--template="], cwd=cwd, capture_output=True,
                                      creationflags=NO_WINDOW, timeout=10)
                if init.returncode:
                    return "Failed", "Git could not initialize Codex's temporary repository."
            last = Path(scratch) / "last-message.txt"
            # Build runs may write only inside the worktree: keep %TEMP% out of the writable roots, which also
            # spares Codex's Windows sandbox from re-permissioning the whole Temp folder.
            sandbox = (["--sandbox", "workspace-write", "-C", cwd,
                        "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
                        "-c", "sandbox_workspace_write.exclude_slash_tmp=true"]
                       if workspace else ["--sandbox", "read-only"])
            turn_over = threading.Event()
            command = [executable, "-a", "never", *(["--search"] if web else []), "exec", *sandbox,
                       "--skip-git-repo-check", "--ephemeral", "--json",
                       "-c", f"mcp_servers={connectors.for_codex(servers)}", "-o", str(last)]
            if model:
                command += ["-m", model]
            if effort:
                command += ["-c", f"model_reasoning_effort={json.dumps(effort)}"]
            for index, photo in enumerate(photos, start=1):
                image = Path(scratch) / f"attachment-{index}.jpg"
                image.write_bytes(photo.data)
                command += ["--image", str(image)]
            command.append("-")
            messages = []
            if workspace:
                activity(f"Working in {workspace['branch']}")

            def on_out(line):
                event = json.loads(line)
                kind, item = event.get("type"), event.get("item") or {}
                item_type = item.get("type")
                if kind == "item.completed" and item_type == "agent_message":
                    emit("delta", ("\n\n" if messages else "") + item.get("text", ""))
                    messages.append(item.get("text", ""))
                elif kind == "item.completed" and item_type == "reasoning":
                    activity("Thinking · " + re.sub(r"\s+", " ", item.get("text", ""))[:200])
                elif kind == "item.started" and item_type == "command_execution":
                    activity("$ " + str(item.get("command", "")))
                elif kind == "item.started" and item_type == "mcp_tool_call":
                    given = item.get("arguments")
                    activity(f"Connector · {item.get('server')}.{item.get('tool')}"
                             + (" " + (given if isinstance(given, str) else json.dumps(given, ensure_ascii=False))[:160] if given else ""))
                elif kind == "item.completed" and item_type == "mcp_tool_call":
                    activity(f"Connector {item.get('status')} · {item.get('server')}.{item.get('tool')}"
                             + (f" — {item['error']}" if item.get("error") else ""))
                elif kind == "item.completed" and item_type == "web_search":
                    activity("Web search · " + str(item.get("query", "")))
                elif kind == "turn.completed":
                    turn_over.set()
                    u = event.get("usage") or {}
                    default_model = _models.get("codex", ([], "", ""))[1]
                    emit("usage", usage(u.get("input_tokens"), u.get("output_tokens"), u.get("cached_input_tokens"),
                                        u.get("reasoning_output_tokens"), model=model or default_model or None))
                elif kind in ("turn.failed", "error"):
                    message = (event.get("error") or {}).get("message") or event.get("message") or str(event)
                    failure.append(message)
                    activity("Error · " + message)
                    if kind == "turn.failed":
                        turn_over.set()

            outcome, code, stdout, stderr = run_process(
                command, cwd, payload.encode("utf-8"), stop, TIMEOUT, on_out=on_out, on_err=activity,
                finished=turn_over)
            if failure and turn_over.is_set() and not messages:
                code = code or 1
            reply = last.read_text(encoding="utf-8", errors="replace").strip() if last.is_file() else ""
            reply = reply or (messages[-1].strip() if messages else "")

        elif agent_id == "claude":
            file_tools = ["Read", "Edit", "Write", "Glob", "Grep"] if workspace else []
            web_tools = ["WebSearch", "WebFetch"] if web else []
            command = [executable, "-p", "--tools", ",".join(file_tools + web_tools)]
            allowed = web_tools + [name for s in servers for name in
                                   ([f"mcp__{s['name']}__{tool}" for tool in s["tools"]] if s.get("tools") else [f"mcp__{s['name']}"])]
            if servers:
                config = Path(scratch) / "mission-mcp.json"
                config.write_text(json.dumps(connectors.for_claude(servers)), encoding="utf-8")
                command += ["--mcp-config", str(config)]
            if workspace:  # acceptEdits keeps file reads and edits inside cwd; allowing "Write" by name would not
                command += ["--permission-mode", "acceptEdits", "--strict-mcp-config"]
                if allowed:
                    command += ["--allowedTools", ",".join(allowed)]
            elif allowed:
                command += ["--permission-mode", "dontAsk", "--strict-mcp-config", "--allowedTools", ",".join(allowed)]
            else:  # no tools at all; dontAsk denies anything else ("plan" mode nudges Claude to write plan files)
                command += ["--permission-mode", "dontAsk", "--disallowedTools", "mcp__*", "--strict-mcp-config"]
            command += ["--no-session-persistence", "--output-format", "stream-json", "--verbose",
                        "--include-partial-messages"]
            if model:
                command += ["--model", model]
            if budget:
                command += ["--max-budget-usd", f"{float(budget):.2f}"]
                activity(f"Budget limit ${float(budget):.2f}")
            data = payload
            if photos:
                command += ["--input-format", "stream-json"]
                data = claude_image_prompt(payload, photos)

            def on_out(line):
                event = json.loads(line)
                kind = event.get("type")
                if kind == "stream_event":
                    inner = event.get("event", {})
                    delta = inner.get("delta", {})
                    if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                        emit("delta", delta.get("text", ""))
                elif kind == "rate_limit_event":
                    from . import quota
                    quota.remember_claude(event)
                    status = (event.get("rate_limit_info") or {}).get("status")
                    if status and status != "allowed":
                        activity(f"Plan limit · {status}")
                elif kind == "system" and event.get("subtype") == "init":
                    connected = [f"{s['name']} ({s['status']})" for s in event.get("mcp_servers") or []]
                    activity(f"Session started · model {event.get('model', '?')}"
                             + (f" · connectors: {', '.join(connected)}" if connected else ""))
                elif kind == "assistant":
                    for block in event.get("message", {}).get("content", []):
                        if block.get("type") == "tool_use":
                            name = block.get("name", "")
                            tool_input = block.get("input") or {}
                            if name.startswith("mcp__"):
                                activity(f"Connector · {name} {json.dumps(tool_input)[:160]}")
                            else:
                                target = str(tool_input.get("file_path") or tool_input.get("pattern")
                                             or tool_input.get("query") or tool_input.get("url") or "")
                                if workspace and target.lower().startswith(workspace["path"].lower()):
                                    target = target[len(workspace["path"]):].lstrip("\\/") or "."
                                activity(f"{name} · {target}")
                        elif block.get("type") == "text":
                            emit("delta", "\n\n")  # separates text before/after a tool call
                elif kind == "result":
                    u = event.get("usage") or {}
                    cache_read = u.get("cache_read_input_tokens") or 0
                    total_in = (u.get("input_tokens") or 0) + cache_read + (u.get("cache_creation_input_tokens") or 0)
                    models = ", ".join((event.get("modelUsage") or {}).keys()) or model or None
                    emit("usage", usage(total_in, u.get("output_tokens"), cache_read, 0,
                                        event.get("total_cost_usd"), models))
                    activity(f"Finished in {event.get('duration_ms', 0) / 1000:.1f}s · {event.get('num_turns', 1)} turn(s)")

            outcome, code, stdout, stderr = run_process(
                command, cwd, data.encode("utf-8"), stop, TIMEOUT, on_out=on_out, on_err=activity)
            reply = ""
            for event in reversed(list(json_lines(stdout))):
                if event.get("type") == "result":
                    reply = (event.get("result") or "").strip()
                    if event.get("is_error") and not outcome:
                        return "Failed", reply or "Claude Code reported an unsuccessful run."
                    break

        elif agent_id == "copilot":
            usage_file = Path(scratch) / "copilot-usage.json"
            command = [executable, "--output-format", "json", "--stream", "on", "--no-ask-user", "--no-auto-update",
                       "--no-color", "--disable-builtin-mcps", "--disallow-temp-dir",
                       "--usage-output-file", str(usage_file), "-C", cwd]
            from .env import loaded_names
            if loaded_names():  # keys from .env stay out of the commands Copilot runs
                command += ["--secret-env-vars", ",".join(loaded_names())]
            # Non-interactive Copilot denies any tool request no rule allows. Commands it recognises as
            # read-only still run; file edits only in build missions; git history changes never.
            if workspace:
                command += ["--allow-tool", "write", "--deny-tool", "shell(git commit)", "--deny-tool", "shell(git push)",
                            "--deny-tool", "shell(git checkout)", "--deny-tool", "shell(git reset)"]
            else:
                command += ["--deny-tool", "write", "--deny-tool", "shell", "--no-custom-instructions"]
            if servers:
                config = Path(scratch) / "copilot-mcp.json"
                config.write_text(json.dumps(connectors.for_copilot(servers)), encoding="utf-8")
                command += ["--additional-mcp-config", "@" + str(config)]
                for s in servers:
                    command += ["--allow-tool", s["name"]]
            if model:
                command += ["--model", model]
            if effort:
                command += ["--reasoning-effort", effort]
            for index, photo in enumerate(photos, start=1):
                image = Path(scratch) / f"attachment-{index}.jpg"
                image.write_bytes(photo.data)
                command += ["--attachment", str(image)]
            if workspace:
                activity(f"Working in {workspace['branch']} · file edits and read-only commands allowed")
            messages, streamed, calls = [], set(), {}

            def describe(name, args):
                if isinstance(args, str):  # apply_patch sends the patch text
                    files = re.findall(r"^\*\*\* (?:Update|Add|Delete) File: (.+)$", args, re.M)
                    target = ", ".join(files) or args[:120]
                elif isinstance(args, dict):
                    target = str(args.get("command") or args.get("path") or args.get("pattern") or args.get("query")
                                 or args.get("url") or "")
                else:
                    target = ""
                if workspace:
                    target = re.sub(re.escape(workspace["path"]) + r"[\\/]?", "", target, flags=re.I)
                return f"{name} · {target}"[:300] if target else name

            def on_out(line):
                event = json.loads(line)
                kind, data = event.get("type", ""), event.get("data") or {}
                if kind == "assistant.message_delta":
                    text = data.get("deltaContent") or data.get("content") or ""
                    if text:
                        if data.get("messageId") not in streamed and messages:
                            emit("delta", "\n\n")
                        streamed.add(data.get("messageId"))
                        emit("delta", text)
                elif kind == "assistant.message":
                    text = data.get("content") or ""
                    if text.strip():
                        if data.get("messageId") not in streamed:
                            emit("delta", ("\n\n" if messages else "") + text)
                        messages.append(text)
                elif kind == "tool.execution_start":
                    label = describe(data.get("toolName", "tool"), data.get("arguments"))
                    calls[data.get("toolCallId")] = label
                    activity(label)
                elif kind == "tool.execution_complete" and data.get("success") is False:
                    result = data.get("result") or {}
                    error = data.get("error") or (result.get("content") if isinstance(result, dict) else result) or ""
                    error = error.get("message", "") if isinstance(error, dict) else str(error)
                    label = calls.get(data.get("toolCallId")) or data.get("toolName", "tool")
                    verb = "Refused" if "permission denied" in error.lower() else "Failed"
                    activity(f"{verb} · {label}" + (f" — {error[:160]}" if verb == "Failed" and error else ""))
                elif kind == "session.auto_mode_resolved" and data.get("chosenModel"):
                    activity(f"Auto picked {data['chosenModel']}")
                elif kind == "assistant.reasoning" and (data.get("content") or "").strip():
                    activity("Thinking · " + re.sub(r"\s+", " ", data["content"])[:200])
                elif kind.endswith(".error") or kind == "error":
                    message = data.get("message") or event.get("message") or str(data or event)[:300]
                    failure.append(message)
                    activity("Error · " + message)
                elif kind == "result":
                    u = event.get("usage") or {}
                    if u.get("premiumRequests"):
                        activity(f"Premium requests · {u['premiumRequests']}")

            outcome, code, stdout, stderr = run_process(
                command, cwd, payload.encode("utf-8"), stop, TIMEOUT, on_out=on_out, on_err=activity)
            reply = messages[-1].strip() if messages else ""
            try:
                report = json.loads(usage_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                report = None
            if report:
                metrics = report.get("modelMetrics") or {}
                names = list(metrics) if isinstance(metrics, dict) else []
                _remember_copilot_models(names)
                cache_read = _sum_key(metrics, "cacheReadTokens")
                emit("usage", usage(_sum_key(metrics, "inputTokens"), _sum_key(metrics, "outputTokens"), cache_read,
                                    _sum_key(metrics, "reasoningTokens"), None, ", ".join(names) or model or None))
                credits = (report.get("totalNanoAiu") or 0) / 1e9
                if credits:
                    activity(f"Used {credits:.2f} AI credits")
            if code and "authentication" in stderr.lower():
                return "Unavailable", ("GitHub Copilot isn't signed in. Run `copilot login` in a terminal "
                                       "(it opens github.com in your browser), then run the mission again.")

        else:  # antigravity, text only, headless
            command = [executable, "--mode", "plan", "--input-format", "stream-json", "--output-format", "stream-json"]
            if model:
                command += ["--model", model]
            data = json.dumps({"event": "user", "message": {"content": payload}}, ensure_ascii=False) + "\n"

            def on_out(line):
                event = json.loads(line)
                step = event.get("step_update") or {}
                if step.get("text_delta"):
                    emit("delta", step["text_delta"])
                elif step.get("step_type") == "tool" and step.get("state") == "ACTIVE":
                    activity(f"Tool · {step.get('tool_name', 'tool')}")
                elif event.get("event") == "init":
                    activity("Session started")
                elif event.get("event") == "result":
                    u = (event.get("result") or {}).get("usage") or {}
                    emit("usage", usage((u.get("input_tokens") or 0) + (u.get("cache_read_tokens") or 0),
                                        u.get("output_tokens"), u.get("cache_read_tokens"), u.get("thinking_tokens"),
                                        model=model or None))

            outcome, code, stdout, stderr = run_process(
                command, cwd, data.encode("utf-8"), stop, TIMEOUT, on_out=on_out, on_err=activity)
            reply = ""
            for event in json_lines(stdout):
                if event.get("event") == "result":
                    response = event.get("result") or {}
                    if response.get("status") != "SUCCESS" and not outcome:
                        return "Failed", response.get("error") or "Antigravity reported an unsuccessful run."
                    reply = (response.get("response") or "").strip()

        if outcome == "Stopped":
            return "Stopped", "The run was stopped from Mission Control."
        if outcome == "Timed out":
            return "Timed out", f"The agent exceeded {TIMEOUT // 60} minutes."
        if code:
            diagnostic = ("\n".join(failure) or stderr.strip() or reply)[-1500:]
            return "Failed", f"CLI exited with code {code}.\n\n{diagnostic}"
        if not reply:
            return "Failed", "\n".join(failure) or "The CLI returned an empty reply. Check that it is signed in."
        return "Done", reply


def safe_name(name):
    return re.sub(r"[^\w.-]+", "-", name).strip("-")[:60] or "photo"


# ---------------- a mission ----------------

class Run:
    """One mission fanned out to several agents. Publishes every change through broker.publish."""

    def __init__(self, broker, vault, mission, handoff_name, lanes, photos, memory, handoff, servers=(),
                 repo=None, synth=None, budget=None, minutes=None, on_finish=None, project=None):
        self.id = uuid.uuid4().hex[:8]
        self.project = project            # {"file", "name"} when started from a project
        self.repo = repo                  # build mission: each agent edits its own worktree of this repo
        self.synth = synth                # {"agent", "model"} merges the answers when lanes finish
        self.budget = budget              # USD cap per agent (Claude enforces it)
        self.timeout = int(minutes * 60) if minutes else TIMEOUT_SECONDS
        self.on_finish = on_finish
        self.synthesis = None
        self.broker = broker
        self.vault = vault
        self.mission = mission
        self.handoff_name = handoff_name
        self.photos = tuple(photos)
        self.memory = memory
        self.handoff = handoff
        self.servers = list(servers)
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.state = "running"
        self.report = None
        self.started = time.time()
        if repo:  # the advise-mode default assignments ("propose a plan"…) would stop agents from building
            lanes = {aid: {**o, "angle": AGENTS[aid]["build_angle"] if o["angle"] == AGENTS[aid]["angle"] else o["angle"]}
                     for aid, o in lanes.items()}
        self.lanes = {aid: {"agent": aid, "angle": o["angle"], "model": o.get("model", ""), "effort": o.get("effort", ""),
                            "status": "Queued", "started": None, "ended": None, "output": "", "activity": [],
                            "usage": None, "worktree": None} for aid, o in lanes.items()}

    def snapshot(self):
        with self.lock:
            return {"id": self.id, "state": self.state, "mission": self.mission, "report": self.report,
                    "started": self.started, "handoff": self.handoff_name, "repo": self.repo,
                    "project": self.project,
                    "budget": self.budget, "minutes": self.timeout // 60,
                    "photos": [p.path.name for p in self.photos], "connectors": [s["label"] for s in self.servers],
                    "synthesis": json.loads(json.dumps(self.synthesis)),
                    "lanes": json.loads(json.dumps(self.lanes))}

    def outcome_line(self):
        return ", ".join(f"{AGENTS[a]['name']} {lane['status']}" for a, lane in self.lanes.items())

    def publish(self, payload):
        self.broker.publish({"run": self.id, **payload})

    def emit(self, agent_id, kind, value):
        lane = self.synthesis if agent_id == "synthesis" else self.lanes[agent_id]
        with self.lock:
            if kind == "delta":
                lane["output"] += value
            elif kind == "activity":
                lane["activity"] = (lane["activity"] + [value])[-200:]
            elif kind == "usage":
                lane["usage"] = value
        self.publish({"type": "lane", "agent": agent_id, "kind": kind,
                      **({"usage": value} if kind == "usage" else {"text": value})})

    def set_status(self, agent_id, status, output=None):
        lane = self.synthesis if agent_id == "synthesis" else self.lanes[agent_id]
        with self.lock:
            lane["status"] = status
            now = time.time()
            if status == "Running":
                lane["started"] = now
            else:
                lane["ended"] = now
            if output is not None:
                lane["output"] = output
            snapshot = dict(lane)
        self.publish({"type": "lane", "agent": agent_id, "kind": "status", "lane": snapshot})

    def start(self):
        for agent_id in self.lanes:
            threading.Thread(target=self.worker, args=(agent_id,), daemon=True).start()
        self.publish({"type": "run", "snapshot": self.snapshot()})

    def worker(self, agent_id):
        from . import connectors, gitops, skills
        spec = AGENTS[agent_id]
        self.set_status(agent_id, "Running")
        workspace, offered, context = None, [], self.handoff
        try:
            executable = agent_executable(spec["command"])
            if not executable:
                status, reply = "Unavailable", f"Install `{spec['command']}` and sign in with its official CLI."
            else:
                if self.repo:
                    workspace = gitops.create_agent_worktree(self.vault, self.repo, self.id, agent_id)
                    with self.lock:
                        self.lanes[agent_id]["worktree"] = workspace
                    self.emit(agent_id, "activity", f"Worktree ready · {workspace['branch']}")
                    # The agent picks its own skills from a short list; opening them needs file tools, so build runs only.
                    offered = skills.shortlist(skills.enabled(self.vault), f"{self.mission} {self.lanes[agent_id]['angle']}")
                    skills.offer(offered, workspace["path"])
                    context = ((context or "") + skills.menu(offered)) or None
                status, reply = run_agent(agent_id, executable, self.mission, self.lanes[agent_id], self.memory,
                                          context, self.stop, self.photos, connectors.for_agent(self.servers, agent_id),
                                          lambda kind, value: self.emit(agent_id, kind, value),
                                          workspace=workspace, budget=self.budget, timeout=self.timeout)
        except Exception as exc:  # keep the other lanes alive
            status, reply = "Failed", f"{type(exc).__name__}: {exc}"
        if workspace:
            chosen = skills.used(self.lanes[agent_id]["activity"], offered)
            if chosen:
                self.emit(agent_id, "activity", f"Skills it chose · {', '.join(chosen)}")
            skills.withdraw(workspace["path"])
            try:
                stats = gitops.commit_agent_work(workspace, f"{spec['name']}: {self.mission[:60]}\n\n"
                                                            f"Mission Control run {self.id}")
                with self.lock:
                    self.lanes[agent_id]["worktree"] = {**workspace, **stats}
                self.emit(agent_id, "activity", f"Changes: {stats['files']} files, +{stats['insertions']} "
                                                f"−{stats['deletions']}")
                if status in ("Failed", "Timed out") and stats["files"]:
                    status = "Partial"  # cut short, but its edits are on the branch for review
                    reply = f"{reply}\n\n*The agent stopped early; the changes it made are kept on `{workspace['branch']}`.*"
            except Exception as exc:
                self.emit(agent_id, "activity", f"Could not commit the agent's changes: {exc}")
        self.set_status(agent_id, status, reply)
        with self.lock:
            finished = all(lane["ended"] for lane in self.lanes.values()) and self.state == "running"
            if finished:
                self.state = "saving"
        if finished:
            self.finish()

    def synthesize(self):
        done = {aid: lane for aid, lane in self.lanes.items() if lane["status"] in ("Done", "Partial")}
        if len(done) < 2 or self.stop.is_set():
            return
        agent_id = self.synth.get("agent") or "claude"
        executable = agent_executable(AGENTS[agent_id]["command"])
        if not executable:
            return
        answers = "\n\n".join(f"## {AGENTS[aid]['name']} ({lane['angle']})\n\n{lane['output']}"
                              for aid, lane in done.items())
        with self.lock:
            self.synthesis = {"agent": agent_id, "model": self.synth.get("model", ""), "status": "Queued",
                              "started": None, "ended": None, "output": "", "activity": [], "usage": None}
        self.publish({"type": "run", "snapshot": self.snapshot()})
        self.set_status("synthesis", "Running")
        try:
            status, reply = run_agent(agent_id, executable, self.mission,
                                      {"angle": "Synthesize", "model": self.synth.get("model", "")}, "", None,
                                      self.stop, (), (), lambda kind, value: self.emit("synthesis", kind, value),
                                      budget=self.budget, timeout=self.timeout,
                                      payload=SYNTH_PROMPT.format(mission=self.mission, answers=answers))
        except Exception as exc:
            status, reply = "Failed", f"{type(exc).__name__}: {exc}"
        self.set_status("synthesis", status, reply)

    def finish(self):
        if self.synth:
            self.synthesize()
        try:
            report = save_report(self.vault, self.mission, self.handoff_name, self.lanes, self.photos,
                                 connectors=[s["label"] for s in self.servers], synthesis=self.synthesis,
                                 repo=self.repo, project=self.project)
            report_name = report.name
        except OSError as exc:
            report_name = None
            self.publish({"type": "toast", "level": "error", "text": f"Could not save the report: {exc}"})
        with self.lock:
            statuses = {lane["status"] for lane in self.lanes.values()}
            self.state = "stopped" if self.stop.is_set() else ("done" if statuses == {"Done"} else "partial")
            self.report = report_name
        if self.on_finish:
            try:
                self.on_finish(self)
            except Exception as exc:
                self.publish({"type": "toast", "level": "error", "text": f"Could not update the task: {exc}"})
        self.publish({"type": "run", "snapshot": self.snapshot()})


def save_attachments(vault, photos, stamp):
    folder = vault / "Missions" / "Attachments"
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for index, photo in enumerate(photos, start=1):
        target = folder / f"{stamp} {index} {safe_name(Path(photo.path.name).stem)}.jpg"
        target.write_bytes(photo.data)
        saved.append(target.relative_to(vault).as_posix())
    return saved


def save_report(vault, mission, handoff_name, lanes, photos=(), prepared=False, connectors=(), synthesis=None,
                repo=None, project=None):
    folder = vault / "Missions"
    folder.mkdir(exist_ok=True)
    now = dt.datetime.now().astimezone()
    stamp = now.strftime("%Y-%m-%d %H%M%S")
    report = folder / f"Mission {stamp} {uuid.uuid4().hex[:6]}.md"
    statuses = [lane["status"] for lane in lanes.values()]
    overall = "prepared" if prepared else ("done" if all(s == "Done" for s in statuses) else "partial")
    usages = [lane.get("usage") for lane in lanes.values() if lane.get("usage")]
    if synthesis and synthesis.get("usage"):
        usages.append(synthesis["usage"])
    tokens = sum(u["total"] for u in usages)
    costs = [u["cost"] for u in usages if u.get("cost") is not None]
    header = ("---\ntype: mission\n"
              f"date: {now.isoformat(timespec='seconds')}\n"
              f"agents: [{', '.join(lanes)}]\n"
              f"status: {overall}\n"
              + (f"tokens_total: {tokens}\n" if usages else "")
              + (f"cost_usd: {sum(costs):.4f}\n" if costs else "")
              + (f"connectors: [{', '.join(connectors)}]\n" if connectors else "")
              + (f"repo: {json.dumps(str(repo), ensure_ascii=False)}\n" if repo else "")
              + (f"project: {json.dumps(Path(project['file']).stem, ensure_ascii=False)}\n" if project else "")
              + "---\n")
    sections = [f"{header}# Mission report\n\n{mission}"]
    if project:
        sections.append(f"Project: [[Projects/{Path(project['file']).stem}|{project['name']}]]")
    if handoff_name:
        sections.append(f"Context note: [[Tasks/{Path(handoff_name).stem}]]")
    if repo:
        rows = ["| Agent | Branch | Files | + | − |", "|---|---|---|---|---|"]
        for agent_id, lane in lanes.items():
            wt = lane.get("worktree")
            if wt:
                rows.append(f"| {AGENTS[agent_id]['name']} | `{wt['branch']}` | {wt.get('files', 0)} | "
                            f"{wt.get('insertions', 0)} | {wt.get('deletions', 0)} |")
        sections.append(f"## Build\n\nRepository: `{repo}`\n\n" + "\n".join(rows))
    if synthesis and synthesis.get("output"):
        sections.append(f"## Synthesis\n\n*By {AGENTS[synthesis['agent']]['name']} · {synthesis['status']}*"
                        f"\n\n{synthesis['output']}")
    if connectors:
        sections.append("Connectors: " + ", ".join(connectors))
    if photos:
        embeds = "\n".join(f"![[{path}]]" for path in save_attachments(vault, photos, stamp))
        sections.append(f"## Photos\n\n{embeds}")
    if usages:
        rows = ["| Agent | Model | Input | Cached | Output | Cost |", "|---|---|---|---|---|---|"]
        for agent_id, lane in lanes.items():
            u = lane.get("usage")
            if u:
                rows.append(f"| {AGENTS[agent_id]['name']} | {u.get('model') or lane.get('model') or 'default'} | "
                            f"{u['input']:,} | {u['cached']:,} | {u['output']:,} | "
                            f"{'$%.4f' % u['cost'] if u.get('cost') is not None else '—'} |")
        if synthesis and synthesis.get("usage"):
            u = synthesis["usage"]
            rows.append(f"| Synthesis | {u.get('model') or synthesis.get('model') or 'default'} | {u['input']:,} | "
                        f"{u['cached']:,} | {u['output']:,} | "
                        f"{'$%.4f' % u['cost'] if u.get('cost') is not None else '—'} |")
        rows.append(f"| **Total** | | | | **{tokens:,} tokens** | {'$%.4f' % sum(costs) if costs else '—'} |")
        sections.append("## Usage\n\n" + "\n".join(rows))
    for agent_id, lane in lanes.items():
        took = ""
        if lane.get("started") and lane.get("ended"):
            took = f" · {lane['ended'] - lane['started']:.0f}s"
        model = lane.get("model") or "default"
        if lane.get("effort"):
            model += f" ({lane['effort']} effort)"
        usage_text = f"\n\n**Usage:** {usage_line(lane['usage'])}" if lane.get("usage") else ""
        sections.append(f"## {AGENTS[agent_id]['name']}\n\n**Assignment:** {lane['angle']}\n\n"
                        f"**Model:** {model}\n\n**Status:** {lane['status']}{took}{usage_text}\n\n{lane['output']}")
    report.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    return report


def prepare_prompts(mission, handoff_name, assignments, photos=()):
    context = "Read Memory.md in the Agent Workspace project."
    if handoff_name:
        context += f" Also read Tasks/{handoff_name}."
    if photos:
        context += " Use the attached photos as reference."
    return {
        agent_id: (f"{context}\n\nMission: {mission}\n\nYour assignment: {angle}. "
                   "Reply in this chat with your findings and next steps. Leave shared files unchanged.")
        for agent_id, angle in assignments.items()
    }
