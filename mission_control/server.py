"""Local HTTP + Server-Sent Events API for the Mission Control UI. Binds to 127.0.0.1 only."""
import json
import mimetypes
import os
import queue
import re
import secrets
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

from mission_photos import load_photo_bytes

from . import __version__, browser, connectors, core, gitops, images, paths, projects, quota, results, settings, skills, team, update, vault as notes, whatsnew

WEB = Path(__file__).resolve().parent / "web"


def code_version():
    """Fingerprint of the Python code on disk. A server whose fingerprint differs is running older code."""
    import hashlib
    if paths.FROZEN:  # the packaged app has no .py files
        return f"installed-{__version__}"
    digest = hashlib.sha1()
    for path in sorted(Path(__file__).resolve().parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


CODE_VERSION = code_version()
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg")
MAX_BODY = 60 * 1024 * 1024


class Broker:
    def __init__(self):
        self.subscribers = set()
        self.lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue(maxsize=5000)
        with self.lock:
            self.subscribers.add(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.subscribers.discard(q)

    def publish(self, event):
        with self.lock:
            targets = list(self.subscribers)
        for q in targets:
            try:
                q.put_nowait(event)
            except queue.Full:
                pass


class App:
    def __init__(self, vault, port):
        self.vault = Path(vault).resolve()
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self.broker = Broker()
        self.photos = {}
        self.run = None
        self.image_job = None
        self.agents = []
        self.last_seen = 0.0
        self.quit = threading.Event()  # set to close the app for an update
        self.updater = update.Updater(self.broker.publish, lambda: self.busy, self.quit.set)
        threading.Thread(target=self.refresh_agents, daemon=True).start()
        whatsnew.start()  # before the scan below saves settings
        skills.rescan(self.vault, lambda: self.broker.publish({"type": "skills"}))

    def refresh_agents(self, refresh=False):
        self.agents = core.agent_inventory(refresh)
        self.broker.publish({"type": "agents", "agents": self.agents})
        return self.agents

    @property
    def busy(self):
        return bool((self.run and self.run.state in ("running", "saving")) or
                    (self.image_job and self.image_job.state == "running"))

    @property
    def mission_busy(self):
        return self.updater.step == "installing" or bool(self.run and self.run.state in ("running", "saving"))


class Handler(BaseHTTPRequestHandler):
    server_version = "MissionControl/1.0"
    app: App = None  # set by make_server

    def log_message(self, *args):
        pass

    # ---------- plumbing ----------
    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def body_bytes(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("That upload is too large.")
        return self.rfile.read(length) if length else b""

    def body_json(self):
        raw = self.body_bytes()
        return json.loads(raw.decode("utf-8")) if raw else {}

    def allowed_host(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}")

    def authorized(self, query):
        token = self.headers.get("X-Token") or (query.get("t") or [""])[0]
        return secrets.compare_digest(token, self.app.token)

    def dispatch(self, method):
        url = urlparse(self.path)
        path, query = unquote(url.path), parse_qs(url.query)
        if not self.allowed_host():
            return self.send_json({"error": "Bad host"}, 403)
        try:
            if method == "GET" and not path.startswith(("/api/", "/vault-file", "/mcp/")):
                return self.static(path)
            if path == "/api/hello":
                # The launcher compares the version to replace a server still running older code.
                return self.send_json({"app": "mission-control", "version": CODE_VERSION, "pid": os.getpid(),
                                       "busy": self.app.busy})
            if path == "/mcp/browser":  # for the agents; every job has its own key instead of the window's token
                return self.mcp_browser(method)
            if not self.authorized(query):
                return self.send_json({"error": "Unauthorized"}, 401)
            if path == "/vault-file":
                return self.vault_file(query)
            for pattern, handler_method, name in ROUTES:
                match = re.fullmatch(pattern, path)
                if match and handler_method == method:
                    return getattr(self, name)(*match.groups(), query=query)
            self.send_json({"error": "Not found"}, 404)
        except (ValueError, FileNotFoundError, KeyError) as exc:
            self.send_json({"error": str(exc)}, 400)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:
            traceback.print_exc()
            try:
                self.send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            except OSError:
                pass

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")

    # ---------- static ----------
    def static(self, path):
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB / name).resolve()
        if not target.is_relative_to(WEB) or not target.is_file():
            return self.send_json({"error": "Not found"}, 404)
        body = target.read_bytes()
        if name == "index.html":
            body = body.replace(b"__TOKEN__", self.app.token.encode())
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        self.send_bytes(body, ctype)

    def vault_file(self, query):
        relative = (query.get("path") or [""])[0]
        candidates = [relative, f"Missions/Attachments/{relative}", f"Missions/{relative}"]
        for candidate in candidates:
            try:
                target = notes.inside(self.app.vault, candidate, IMAGE_TYPES)
            except ValueError:
                continue
            if target.is_file():
                return self.send_bytes(target.read_bytes(), mimetypes.guess_type(target.name)[0] or "image/png")
        self.send_json({"error": "Not found"}, 404)

    # ---------- state & events ----------
    def api_state(self, query):
        app = self.app
        self.send_json({
            "vault": str(app.vault), "vaultName": app.vault.name, "agents": app.agents or app.refresh_agents(),
            "run": app.run.snapshot() if app.run else None,
            "handoffs": sorted(p.name for p in (app.vault / "Tasks").glob("*.md")),
        })

    def api_refresh_agents(self, query):
        self.send_json({"agents": self.app.refresh_agents(refresh=True)})

    def api_heartbeat(self, query):
        self.app.last_seen = time.time()
        self.send_json({"ok": True, "busy": self.app.busy})

    def api_events(self, query):
        self.app.last_seen = time.time()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = self.app.broker.subscribe()
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            while True:
                try:
                    event = q.get(timeout=15)
                    data = json.dumps(event, ensure_ascii=False)
                    self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                self.app.last_seen = time.time()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.app.broker.unsubscribe(q)

    # ---------- photos ----------
    def api_photo_add(self, query):
        name = unquote(self.headers.get("X-Filename") or "photo.png")
        raw = self.body_bytes()
        try:
            photo = load_photo_bytes(Path(name).name, raw)
        except Exception as exc:
            raise ValueError(f"{name}: could not read this image ({exc})")
        photo_id = uuid.uuid4().hex[:10]
        self.app.photos[photo_id] = photo
        self.send_json({"id": photo_id, "name": photo.path.name, "size": len(photo.data)})

    def api_photo_delete(self, photo_id, query):
        self.app.photos.pop(photo_id, None)
        self.send_json({"ok": True})

    # ---------- runs ----------
    def mission_inputs(self, data):
        """agents: {id: {angle, model, effort}} (or {id: angle}). Returns lane options per agent."""
        mission = (data.get("mission") or "").strip()
        lanes = {}
        for aid, value in (data.get("agents") or {}).items():
            if aid not in core.AGENTS:
                continue
            value = value if isinstance(value, dict) else {"angle": value}
            lanes[aid] = {"angle": (value.get("angle") or "").strip() or "Assess the mission independently",
                          "model": (value.get("model") or "").strip(), "effort": (value.get("effort") or "").strip()}
            if lanes[aid]["model"].startswith("-") or lanes[aid]["effort"].startswith("-"):
                raise ValueError("A model or effort can't start with '-'.")  # it would read as a CLI flag
        if not mission or not lanes:
            raise ValueError("Enter a mission and choose at least one agent.")
        handoff_name = data.get("handoff") or None
        photos = [self.app.photos[pid] for pid in data.get("photos", []) if pid in self.app.photos]
        return mission, handoff_name, lanes, photos

    def run_options(self, data):
        repo = data.get("repo") or None
        if repo:
            repo = str(gitops.checked(self.app.vault, repo))
        synth = data.get("synth") or None
        if synth and synth.get("agent") not in core.AGENTS:
            synth = None
        budget = float(data["budget"]) if data.get("budget") not in (None, "", 0) else None
        if budget is not None and not 0 < budget <= 100:
            raise ValueError("Set a budget between $0.01 and $100.")
        minutes = int(data["minutes"]) if data.get("minutes") else None
        if minutes is not None and not 1 <= minutes <= 120:
            raise ValueError("Set a time limit between 1 and 120 minutes.")
        return {"repo": repo, "synth": synth, "budget": budget, "minutes": minutes}

    def start_run(self, data, on_finish=None):
        app = self.app
        if app.mission_busy:
            raise ValueError("A mission is already running. Stop it first.")
        mission, handoff_name, lanes, photos = self.mission_inputs(data)
        options = self.run_options(data)
        servers = connectors.resolve(app.vault, data.get("connectors") or [])
        if data.get("project"):  # the project's rule about who edits a live app also holds here; there is no boss, so nobody is it
            rules = {c["name"].lower(): c for c in projects.read_project(app.vault, data["project"])["connectors"] or []}
            found = {e["name"].lower(): e["id"] for e in connectors.inventory(app.vault)["connectors"] if e["id"] in (data.get("connectors") or [])}
            for server in servers:
                rule = rules.get(server["label"].lower())
                if rule:
                    # here all agents work at the same time, so an app several may edit in turn has no editor either
                    editor = "nobody" if rule["editor"] in ("boss", "everyone") or "+" in rule["editor"] else rule["editor"]
                    server.update(id=found[server["label"].lower()], agents=team.access_for(editor, rule["look"], None))
            connectors.learn_look_tools(app.vault, servers)
        memory = notes.read_memory(app.vault)
        handoff = notes.read_text(notes.inside(app.vault, Path("Tasks") / handoff_name)) if handoff_name else None
        project, handoff, on_finish = self.project_context(data, handoff, on_finish)
        app.run = core.Run(app.broker, app.vault, mission, handoff_name, lanes, photos, memory, handoff, servers,
                           on_finish=on_finish, project=project, **options)
        app.run.start()
        return app.run

    def project_context(self, data, handoff=None, on_finish=None):
        """(project, context text, on_finish) for a mission, with the chosen project's brief and log added."""
        app, project = self.app, None
        if data.get("project"):
            # The project's brief (state, next step, recent outcomes, open tasks) goes to every agent, and the
            # finished mission is logged back to the project note so the next one starts from here.
            info, brief = projects.context(app.vault, data["project"])
            project = {"file": info["file"], "name": info["name"]}
            handoff = brief + (f"\n\n# Task handoff note\n\n{handoff}" if handoff else "")
            task_finish = on_finish

            def on_finish(run, task_finish=task_finish):
                if task_finish:
                    task_finish(run)
                line = f"{time.strftime('%Y-%m-%d %H:%M')} · {getattr(run, 'log_title', run.mission.splitlines()[0])[:90]} · {run.outcome_line()}"
                if run.report:
                    line += f" · [[Missions/{Path(run.report).stem}]]"
                projects.log_run(app.vault, project["file"], line, run.report)
                app.broker.publish({"type": "projects"})
        return project, handoff, on_finish

    def api_run(self, query):
        self.send_json(self.start_run(self.body_json()).snapshot())

    # ---------- updates ----------
    def api_whatsnew(self, query):
        self.send_json(whatsnew.status())

    def api_whatsnew_seen(self, query):
        settings.set_seen_version(__version__)
        self.send_json({"ok": True})

    def api_update(self, query):
        self.send_json(self.app.updater.status())

    def api_update_check(self, query):
        self.app.updater.check()
        self.send_json(self.app.updater.status())

    def api_update_auto(self, query):
        settings.set_auto_update_check(self.body_json().get("on"))
        self.send_json(self.app.updater.status())

    def api_update_install(self, query):
        self.app.updater.install()
        self.send_json(self.app.updater.status())

    # ---------- skills ----------
    def api_skills(self, query):
        self.send_json(skills.public(self.app.vault))

    def api_skill_text(self, query):
        skill = skills.find(self.app.vault, (query.get("id") or [""])[0])
        text = Path(skill["path"]).read_text(encoding="utf-8-sig", errors="replace")
        self.send_json({"id": skill["id"], "path": skill["path"], "text": text[:200_000]})

    def api_skills_switch(self, query):
        data = self.body_json()
        settings.switch_skills(data.get("ids") or [], data.get("on"))
        self.send_json(skills.public(self.app.vault))

    def api_skills_scan(self, query):
        skills.rescan(self.app.vault, lambda: self.app.broker.publish({"type": "skills"}))
        self.send_json({"ok": True})

    # ---------- boss missions ----------
    def api_team(self, query):
        """What the user can put on a team: workers with their usual role, skills, and who may use each connector."""
        found = connectors.inventory(self.app.vault)["connectors"]
        known = connectors._json(connectors.TOOLS_FILE)
        self.send_json({"roles": team.ROLES, "images": team.IMAGE_WORKER,
                        "webAgents": sorted(team.WEB_AGENTS), "browser": bool(browser.find_edge()), "floor": quota.FLOOR, "skillsOn": len(skills.enabled(self.app.vault)),
                        "connectorLook": {c["name"]: known.get(c["id"], {}).get("look") for c in found}})

    def api_team_run(self, query):
        app, data = self.app, self.body_json()
        if app.mission_busy:
            raise ValueError("A mission is already running. Stop it first.")
        mission = (data.get("mission") or "").strip()
        if not mission:
            raise ValueError("Write a mission first.")
        config = team.clean_config(data)
        picked = {str(c.get("id")): c for c in data.get("connectors") or [] if isinstance(c, dict)}
        servers = []
        for connector_id, choice in picked.items():
            for server in connectors.resolve(app.vault, [connector_id]):
                if not any(s["name"] == server["name"] for s in servers):
                    access = team.access_for(choice.get("editor") or "boss", choice.get("look") is not False, config["boss"]["agent"])
                    servers.append({**server, "id": connector_id, "agents": access})
        photos = [app.photos[pid] for pid in data.get("photos", []) if pid in app.photos]
        repo = str(gitops.checked(app.vault, data["repo"])) if data.get("repo") else None
        project, context, on_finish = self.project_context(data)
        app.run = team.TeamRun(app.broker, app.vault, mission, config, servers, skills.enabled(app.vault), photos,
                               notes.read_memory(app.vault), context or "", app.agents or app.refresh_agents(),
                               repo=repo, project=project, on_finish=on_finish, port=app.port)
        app.run.start()
        self.send_json(app.run.snapshot())

    def api_team_say(self, query):
        run, data = self.app.run, self.body_json()
        if not isinstance(run, team.TeamRun) or run.id != data.get("run"):
            raise ValueError("Open the mission again from History to go on with it.")
        run.say(str(data.get("text") or ""), [self.app.photos[i] for i in data.get("photos") or [] if i in self.app.photos])
        self.send_json(run.snapshot())

    def _team_run(self, run_id):
        run = self.app.run
        if not isinstance(run, team.TeamRun) or run.id != run_id:
            raise ValueError("Open the mission again from History to see its files.")
        return run

    # ---------- the team's browser ----------
    def mcp_browser(self, method):
        """The browser as an MCP server (streamable HTTP, answers as plain JSON, no sessions)."""
        found = getattr(self.app.run, "browser", None)
        message = self.body_json()
        if method != "POST":
            return self.send_json({"error": "Use POST"}, 405)
        if not found or not found.view_for(self.headers.get("X-Browser-Key")):
            return self.send_json({"error": "Unknown browser key"}, 401)
        key = self.headers["X-Browser-Key"]
        answers = [a for a in (found.handle(key, m) for m in (message if isinstance(message, list) else [message])) if a]
        if not answers:
            return self.send_bytes(b"", "application/json", 202)
        self.send_json(answers if isinstance(message, list) else answers[0])

    def api_browser_frame(self, query):
        """The newest picture of a job's page, or the one that belongs to a step. 204 when there is nothing newer than `after`."""
        value = lambda name: (query.get(name) or [""])[0]
        run = self._team_run(value("run"))
        view = run.browser.views.get(value("job")) if run.browser else None
        if not view:
            raise ValueError("This page is no longer kept.")
        picture, number = view.frame, view.frame_number
        if value("step"):
            picture = next((s["picture"] for s in view.steps if str(s["n"]) == value("step")), None)
        elif value("after") == str(number):
            picture = None
        self.send_bytes(picture or b"", "image/jpeg", 200 if picture else 204)

    def api_team_file(self, query):
        self.send_json(results.read(self._team_run((query.get("run") or [""])[0]), (query.get("file") or [""])[0]))

    def api_team_file_open(self, query):
        data = self.body_json()
        results.open_file(self._team_run(data.get("run")), data.get("file"), bool(data.get("show")))
        self.send_json({"ok": True})

    def api_team_open(self, query):
        """Bring a finished boss mission back, to go on talking with its boss."""
        app, file = self.app, str(self.body_json().get("file") or "")
        notes.inside(app.vault, Path("Missions") / file)
        if not (isinstance(app.run, team.TeamRun) and app.run.report == file):
            if app.mission_busy:
                raise ValueError("Another mission is running. Wait for it or stop it first.")
            saved, servers = team.load_state(app.vault, file), []
            for item in saved["connectors"]:
                try:
                    servers += [{**s, "id": item["id"], "agents": item["agents"]} for s in connectors.resolve(app.vault, [item["id"]])]
                except ValueError:
                    continue  # no longer set up on this PC
            gone = saved["project"] and not (app.vault / projects.FOLDER / saved["project"]["file"]).is_file()
            _, context, on_finish = self.project_context({"project": None if gone or not saved["project"] else saved["project"]["file"]})
            app.run = team.TeamRun(app.broker, app.vault, saved["mission"], saved["config"], servers, skills.enabled(app.vault), (),
                                   notes.read_memory(app.vault), context or "", app.agents or app.refresh_agents(),
                                   on_finish=on_finish, port=app.port).restore(saved)
            app.run.refresh()
        self.send_json(app.run.snapshot())

    def api_team_decide(self, query):
        run, data = self.app.run, self.body_json()
        if not isinstance(run, team.TeamRun) or run.id != data.get("run"):
            raise ValueError("That mission isn't running any more.")
        run.decide(data.get("action"), str(data.get("text") or ""))
        self.send_json({"ok": True})

    def api_task_run(self, name, query):
        """Board 'Run': send the task to its owner agent; move the card to review when the reply comes back."""
        app = self.app
        data = self.body_json()
        task = notes.read_task(app.vault, name)
        owner = (task["meta"].get("owner") or "").strip().lower()
        owner = {"claude code": "claude", "claude-code": "claude", "agy": "antigravity", "github copilot": "copilot",
                 "github-copilot": "copilot"}.get(owner, owner)
        if owner not in core.AGENTS:
            raise ValueError("Set the task's owner to codex, claude, antigravity or copilot first.")
        goal = notes.section(task["body"], "Goal") or task["title"]
        scope = notes.section(task["body"], "Scope")
        mission = f"{task['title']}\n\n{goal}" + (f"\n\nScope:\n{scope}" if scope else "")
        lane = dict(data.get("lane") or {})
        lane.setdefault("angle", "Complete this task and report what you did, what you verified and the next action")
        payload = {**data, "mission": mission, "handoff": name, "agents": {owner: lane}}
        project_stem = task["meta"].get("project")
        if project_stem and (app.vault / projects.FOLDER / f"{project_stem}.md").is_file():
            payload["project"] = f"{project_stem}.md"  # the task's project brief comes along

        def on_finish(run):
            lane_state = run.lanes[owner]["status"]
            line = f"{time.strftime('%Y-%m-%d %H:%M')} · {core.AGENTS[owner]['name']} · {lane_state}"
            if run.report:
                line += f" · [[Missions/{Path(run.report).stem}]]"
            notes.log_task_run(app.vault, name, line, status="review" if lane_state == "Done" else None)
            app.broker.publish({"type": "tasks"})

        notes.update_task(app.vault, name, {"status": "in-progress"})
        run = self.start_run(payload, on_finish=on_finish)
        app.broker.publish({"type": "tasks"})
        self.send_json(run.snapshot())

    def api_prepare(self, query):
        mission, handoff_name, lanes, photos = self.mission_inputs(self.body_json())
        assignments = {aid: lane["angle"] for aid, lane in lanes.items()}
        prompts = core.prepare_prompts(mission, handoff_name, assignments, photos)
        lanes = {aid: {**lanes[aid], "status": "Ready to paste", "output": text} for aid, text in prompts.items()}
        report = core.save_report(self.app.vault, mission, handoff_name, lanes, photos, prepared=True)
        self.send_json({"report": report.name, "prompts": prompts})

    def api_stop(self, query):
        if self.app.run:
            self.app.run.stop.set()
        self.send_json({"ok": True})

    # ---------- tasks ----------
    def api_tasks(self, query):
        self.send_json({"tasks": notes.list_tasks(self.app.vault), "columns": notes.COLUMNS})

    def api_task_create(self, query):
        data = self.body_json()
        title = (data.get("title") or "").strip()
        if not title:
            raise ValueError("Give the task a title.")
        name = notes.create_task(self.app.vault, title, data.get("goal", "").strip(), data.get("owner") or "unassigned",
                                 data.get("reviewer") or "unassigned", data.get("status") or "ready",
                                 data.get("scope", "").strip(), (data.get("project") or "").strip())
        if data.get("project"):
            self.app.broker.publish({"type": "projects"})
        self.send_json(notes.read_task(self.app.vault, name))

    def api_task_get(self, name, query):
        self.send_json(notes.read_task(self.app.vault, name))

    def api_task_update(self, name, query):
        self.send_json(notes.update_task(self.app.vault, name, self.body_json()))

    # ---------- profile: settings, connections, models ----------
    def api_settings(self, query):
        self.send_json(settings.public())

    def api_settings_update(self, query):
        self.send_json(settings.update_profile(self.body_json().get("profile") or {}))

    def api_model_add(self, query):
        data = self.body_json()
        result = settings.add_model(data.get("agent", ""), data.get("id", ""), data.get("label", ""))
        self.app.refresh_agents()
        self.send_json(result)

    def api_model_remove(self, query):
        data = self.body_json()
        result = settings.remove_model(data.get("agent", ""), data.get("id", ""))
        self.app.refresh_agents()
        self.send_json(result)

    def api_connections(self, query):
        app = self.app
        self.send_json(settings.connections(app.vault, app.agents or app.refresh_agents(),
                                            refresh=(query.get("refresh") or [""])[0] == "1"))

    def api_sign_in(self, query):
        settings.open_sign_in(self.body_json().get("agent", ""), self.app.agents or self.app.refresh_agents())
        self.send_json({"ok": True})

    # ---------- projects ----------
    def api_projects(self, query):
        self.send_json({"projects": projects.list_projects(self.app.vault)})

    def api_project_create(self, query):
        data = self.body_json()
        repo = data.get("repo") or ""
        if repo:
            repo = str(gitops.checked(self.app.vault, repo))
        agents = [a for a in data.get("agents") or [] if a in core.AGENTS]
        name = projects.create_project(self.app.vault, data.get("name", ""), data.get("summary", ""),
                                       data.get("next", ""), repo, agents, data.get("mode"))
        self.app.broker.publish({"type": "projects"})
        self.send_json(projects.read_project(self.app.vault, name))

    def api_project_get(self, name, query):
        self.send_json(projects.read_project(self.app.vault, name))

    def api_project_update(self, name, query):
        data = self.body_json()
        if data.get("repo"):
            data["repo"] = str(gitops.checked(self.app.vault, data["repo"]))
        if "agents" in data:
            data["agents"] = [a for a in data["agents"] or [] if a in core.AGENTS]
        project = projects.update_project(self.app.vault, name, data)
        self.app.broker.publish({"type": "projects"})
        self.send_json(project)

    def api_project_context(self, name, query):
        _, brief = projects.context(self.app.vault, name)
        self.send_json({"context": brief})

    # ---------- missions & memory ----------
    def api_missions(self, query):
        self.send_json({"missions": notes.list_missions(self.app.vault)})

    def api_mission_get(self, name, query):
        self.send_json(notes.read_mission(self.app.vault, name))

    def api_memory_get(self, query):
        self.send_json({"text": notes.read_memory(self.app.vault)})

    def api_memory_put(self, query):
        notes.write_memory(self.app.vault, self.body_json().get("text", ""))
        self.send_json({"ok": True})

    # ---------- connectors ----------
    def api_connectors(self, query):
        self.send_json(connectors.inventory(self.app.vault))

    def api_connector_add(self, query):
        data = self.body_json()
        connectors.add_workspace(self.app.vault, data.get("name", ""), data)
        self.send_json(connectors.inventory(self.app.vault))

    def api_connector_delete(self, name, query):
        connectors.remove_workspace(self.app.vault, name)
        self.send_json(connectors.inventory(self.app.vault))

    def api_connector_test(self, query):
        self.send_json(connectors.test(self.app.vault, self.body_json().get("id", "")))

    # ---------- git ----------
    def repo_arg(self, query, data=None):
        repo = (data or {}).get("repo") or (query.get("repo") or [""])[0]
        if not repo:
            raise ValueError("Choose a repository.")
        return gitops.checked(self.app.vault, repo)

    def api_git_repos(self, query):
        self.send_json({"repos": gitops.list_repos(self.app.vault), "gh": gitops.gh_available()})

    def api_git_repo_add(self, query):
        try:
            self.send_json({"repos": gitops.add_repo(self.app.vault, self.body_json().get("path", ""))})
        except gitops.GitError as exc:
            raise ValueError(str(exc))

    def api_git_repo_remove(self, query):
        self.send_json({"repos": gitops.remove_repo(self.app.vault, self.body_json().get("path", ""))})

    def api_git_discover(self, query):
        known = {r["path"] for r in gitops.list_repos(self.app.vault)}
        self.send_json({"found": [p for p in gitops.discover() if p not in known]})

    def api_git_status(self, query):
        repo = self.repo_arg(query)
        self.send_json({**gitops.status(repo), "log": gitops.log(repo, 40), "branches": gitops.branches(repo),
                        "worktrees": gitops.worktrees(repo)})

    def api_git_log(self, query):
        ref = (query.get("ref") or ["HEAD"])[0]
        if ref.startswith("-"):
            raise ValueError("Bad ref")
        self.send_json({"log": gitops.log(self.repo_arg(query), 100, ref)})

    def api_git_diff(self, query):
        repo = self.repo_arg(query)
        q = lambda k: (query.get(k) or [""])[0]
        if q("sha"):
            text = gitops.commit_diff(repo, q("sha"))
        elif q("branch"):
            base, branch = q("base") or "HEAD", q("branch")
            if base.startswith("-") or branch.startswith("-"):
                raise ValueError("Bad ref")
            text = gitops.range_diff(repo, base, branch)
        else:
            text = gitops.file_diff(repo, q("path"), staged=q("staged") == "1", untracked=q("untracked") == "1")
        self.send_json({"diff": text})

    def api_git_action(self, query):
        data = self.body_json()
        repo = self.repo_arg(query, data)
        action, paths = data.get("action"), data.get("paths") or []
        try:
            result = {"ok": True}
            if action == "stage":
                gitops.stage(repo, paths)
            elif action == "unstage":
                gitops.unstage(repo, paths)
            elif action == "discard":
                gitops.discard(repo, paths, untracked=bool(data.get("untracked")))
            elif action == "commit":
                result["output"] = gitops.commit(repo, data.get("message", ""), stage_all=bool(data.get("all")))
            elif action == "checkout":
                result["output"] = gitops.checkout(repo, data.get("branch", ""), create=bool(data.get("create")))
            elif action == "fetch":
                result["output"] = gitops.fetch(repo)
            elif action == "pull":
                result["output"] = gitops.pull(repo)
            elif action == "push":
                result["output"] = gitops.push(repo, data.get("branch") or None)
            elif action == "merge":
                result["output"] = gitops.merge_branch(repo, data["branch"], data.get("message") or f"Merge {data['branch']}")
            elif action == "remove-worktree":
                target = Path(data["path"]).resolve()
                if not target.is_relative_to(gitops.mission_worktree_root(self.app.vault).resolve()):
                    raise ValueError("Only Mission Control worktrees can be removed here.")
                gitops.remove_agent_worktree(repo, str(target), data.get("branch", ""))
            elif action == "pr":
                status = gitops.status(repo)
                result.update(gitops.open_pull_request(repo, data.get("branch") or status["branch"],
                                                       data.get("base") or "main", data.get("title") or "Mission Control changes",
                                                       data.get("body") or ""))
            elif action == "issue":
                result.update(gitops.open_issue(repo, data.get("title") or "From Mission Control"))
            elif action in ("editor", "folder"):
                target = gitops.checked(self.app.vault, data["path"]) if data.get("path") else repo
                gitops.open_in_editor(target) if action == "editor" else os.startfile(target)
            else:
                raise ValueError(f"Unknown git action: {action}")
        except gitops.GitError as exc:
            raise ValueError(str(exc))
        self.send_json(result)

    # ---------- usage ----------
    def api_usage_history(self, query):
        self.send_json({"history": notes.usage_history(self.app.vault)})

    def api_quota(self, query):
        self.send_json(quota.snapshot(15 if query.get("fresh") else None))

    # ---------- images ----------
    def api_images(self, query):
        job = self.app.image_job
        self.send_json({"gallery": images.gallery(self.app.vault), "job": job.snapshot() if job else None,
                        "aspects": list(images.ASPECTS)})

    def api_image_generate(self, query):
        app = self.app
        if app.image_job and app.image_job.state == "running":
            raise ValueError("An image is already being generated.")
        data = self.body_json()
        prompt = (data.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("Describe the image you want.")
        photos = [app.photos[pid] for pid in data.get("photos", []) if pid in app.photos]
        app.image_job = images.ImageJob(app.broker, app.vault, prompt, data.get("count") or 1,
                                        data.get("aspect") or "square", data.get("model") or None, photos)
        app.image_job.start()
        self.send_json(app.image_job.snapshot())

    def api_image_stop(self, query):
        if self.app.image_job:
            self.app.image_job.stop.set()
        self.send_json({"ok": True})

    def api_image_delete(self, query):
        self.send_json({"gallery": images.delete(self.app.vault, self.body_json().get("file", ""))})

    def api_image_attach(self, query):
        """Turn a gallery image into a composer attachment."""
        target = notes.inside(self.app.vault, self.body_json().get("file", ""), IMAGE_TYPES)
        photo = load_photo_bytes(target.name, target.read_bytes())
        photo_id = uuid.uuid4().hex[:10]
        self.app.photos[photo_id] = photo
        self.send_json({"id": photo_id, "name": photo.path.name, "size": len(photo.data)})

    # ---------- open in other apps ----------
    def api_open(self, query):
        data = self.body_json()
        vault = self.app.vault
        if data.get("target") == "folder":
            os.startfile(vault)
        elif data.get("target") == "private":
            paths.STATE.mkdir(parents=True, exist_ok=True)
            os.startfile(paths.ENV_FILE.parent)
        elif data.get("target") == "skill":
            os.startfile(Path(skills.find(vault, data.get("id"))["path"]).parent)
        elif data.get("target") == "mission-files":
            root = (vault / "Missions" / "Files").resolve()
            folder = (vault / str(data.get("path") or "")).resolve()
            if not folder.is_relative_to(root) or not folder.is_dir():
                raise ValueError("That mission's folder is gone.")
            os.startfile(folder)
        elif data.get("target") == "vault":
            webbrowser.open("obsidian://open?" + urlencode({"path": str(vault / "Start Here.md")}, quote_via=quote))
        else:
            note = notes.inside(vault, data.get("path", ""))
            webbrowser.open("obsidian://open?" + urlencode({"path": str(note)}, quote_via=quote))
        self.send_json({"ok": True})


ROUTES = [
    (r"/api/state", "GET", "api_state"),
    (r"/api/agents/refresh", "POST", "api_refresh_agents"),
    (r"/api/heartbeat", "POST", "api_heartbeat"),
    (r"/api/events", "GET", "api_events"),
    (r"/api/photos", "POST", "api_photo_add"),
    (r"/api/photos/([\w]+)", "DELETE", "api_photo_delete"),
    (r"/api/run", "POST", "api_run"),
    (r"/api/whatsnew", "GET", "api_whatsnew"),
    (r"/api/whatsnew/seen", "POST", "api_whatsnew_seen"),
    (r"/api/update", "GET", "api_update"),
    (r"/api/update/check", "POST", "api_update_check"),
    (r"/api/update/auto", "POST", "api_update_auto"),
    (r"/api/update/install", "POST", "api_update_install"),
    (r"/api/skills", "GET", "api_skills"),
    (r"/api/skills/text", "GET", "api_skill_text"),
    (r"/api/skills/switch", "POST", "api_skills_switch"),
    (r"/api/skills/scan", "POST", "api_skills_scan"),
    (r"/api/team", "GET", "api_team"),
    (r"/api/team/run", "POST", "api_team_run"),
    (r"/api/team/decide", "POST", "api_team_decide"),
    (r"/api/team/say", "POST", "api_team_say"),
    (r"/api/team/open", "POST", "api_team_open"),
    (r"/api/team/file", "GET", "api_team_file"),
    (r"/api/browser/frame", "GET", "api_browser_frame"),
    (r"/api/team/file/open", "POST", "api_team_file_open"),
    (r"/api/prepare", "POST", "api_prepare"),
    (r"/api/stop", "POST", "api_stop"),
    (r"/api/tasks", "GET", "api_tasks"),
    (r"/api/tasks", "POST", "api_task_create"),
    (r"/api/tasks/([^/]+\.md)", "GET", "api_task_get"),
    (r"/api/tasks/([^/]+\.md)", "PATCH", "api_task_update"),
    (r"/api/settings", "GET", "api_settings"),
    (r"/api/settings", "PATCH", "api_settings_update"),
    (r"/api/settings/models", "POST", "api_model_add"),
    (r"/api/settings/models/remove", "POST", "api_model_remove"),
    (r"/api/connections", "GET", "api_connections"),
    (r"/api/connections/sign-in", "POST", "api_sign_in"),
    (r"/api/projects", "GET", "api_projects"),
    (r"/api/projects", "POST", "api_project_create"),
    (r"/api/projects/([^/]+\.md)", "GET", "api_project_get"),
    (r"/api/projects/([^/]+\.md)", "PATCH", "api_project_update"),
    (r"/api/projects/([^/]+\.md)/context", "GET", "api_project_context"),
    (r"/api/missions", "GET", "api_missions"),
    (r"/api/missions/([^/]+\.md)", "GET", "api_mission_get"),
    (r"/api/memory", "GET", "api_memory_get"),
    (r"/api/memory", "PUT", "api_memory_put"),
    (r"/api/connectors", "GET", "api_connectors"),
    (r"/api/connectors", "POST", "api_connector_add"),
    (r"/api/connectors/([^/]+)", "DELETE", "api_connector_delete"),
    (r"/api/connectors/test", "POST", "api_connector_test"),
    (r"/api/open", "POST", "api_open"),
    (r"/api/tasks/([^/]+\.md)/run", "POST", "api_task_run"),
    (r"/api/git/repos", "GET", "api_git_repos"),
    (r"/api/git/repos", "POST", "api_git_repo_add"),
    (r"/api/git/repos/remove", "POST", "api_git_repo_remove"),
    (r"/api/git/discover", "GET", "api_git_discover"),
    (r"/api/git/status", "GET", "api_git_status"),
    (r"/api/git/log", "GET", "api_git_log"),
    (r"/api/git/diff", "GET", "api_git_diff"),
    (r"/api/git/action", "POST", "api_git_action"),
    (r"/api/usage/history", "GET", "api_usage_history"),
    (r"/api/usage/quota", "GET", "api_quota"),
    (r"/api/images", "GET", "api_images"),
    (r"/api/images", "POST", "api_image_generate"),
    (r"/api/images/stop", "POST", "api_image_stop"),
    (r"/api/images/delete", "POST", "api_image_delete"),
    (r"/api/images/attach", "POST", "api_image_attach"),
]


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return  # the window closed or reloaded mid-request
        super().handle_error(request, client_address)


def make_server(vault, port):
    app = App(vault, port)
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = QuietServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server, app
