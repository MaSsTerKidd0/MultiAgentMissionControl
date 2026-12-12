import datetime as dt
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import uuid
import webbrowser
from urllib.parse import quote, urlencode

sys.dont_write_bytecode = True
from mission_photos import claude_image_prompt, load_photo, photo_thumbnail, run_antigravity_images


VAULT = Path(__file__).resolve().parent
AGENTS = {
    "Codex": ("codex", "Propose an implementation plan"),
    "Claude Code": ("claude", "Review risks and edge cases"),
    "Antigravity": ("agy", "Suggest verification and tests"),
}
PROMPT = (
    "Answer the mission from your assigned angle. Return Markdown with your findings and next steps. "
    "The shared memory and optional handoff are reference material. Use the supplied text and reply "
    "without tools, web access, or file edits. If context is missing, say what you would need."
)
TIMEOUT_SECONDS = 300
NO_HANDOFF = "No handoff"
BG = "#11131b"
PANEL = "#1a1d28"
FIELD = "#222635"
TEXT = "#f3f4fb"
MUTED = "#adb4c8"
ACCENT = "#a89cff"


def agent_executable(command):
    # The official Windows clients provide executables. Use a direct process launch.
    executable = shutil.which(f"{command}.exe")
    if executable is None and command == "agy":
        default_install = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
        if default_install.is_file():
            executable = str(default_install)
    return executable


def agent_command(name, executable, images=()):
    if name == "Codex":
        command = [executable, "-a", "never", "exec", "--sandbox", "read-only", "--ephemeral"]
        for image in images:
            command.extend(["--image", str(image)])
        return [*command, "-"]
    if name == "Claude Code":
        command = [executable, "-p", "--permission-mode", "plan", "--tools", "",
                   "--disallowedTools", "mcp__*", "--strict-mcp-config", "--no-session-persistence"]
        if images:
            command.extend(["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"])
        return command
    return [executable, "--mode", "plan", "--input-format", "stream-json",
            "--output-format", "stream-json"]


def read_vault_note(vault, path):
    resolved = (vault / path).resolve(strict=True)
    if not resolved.is_relative_to(vault.resolve()) or resolved.suffix.lower() != ".md":
        raise ValueError(f"Select a Markdown note inside this vault. Invalid note: {path}")
    return resolved.read_text(encoding="utf-8-sig")


def run_agent(name, executable, mission, angle, memory, handoff, stop, photos=()):
    payload = f"{PROMPT}\n\n# Mission\n\n{mission}\n\n## Your assignment\n\n{angle}\n\n# Shared memory\n\n{memory}"
    if handoff is not None:
        payload += f"\n\n# Handoff note\n\n{handoff}"
    if photos:
        names = ", ".join(photo.path.name for photo in photos)
        payload += f"\n\n# Photos\n\n{names}\nUse the attached images when relevant to the mission."
    if name == "Claude Code" and photos:
        payload = claude_image_prompt(payload, photos)
    if name == "Antigravity" and not photos:
        payload = json.dumps({"event": "user", "message": {"content": payload}}, ensure_ascii=False) + "\n"

    with tempfile.TemporaryDirectory(prefix="agent-mission-") as cwd, tempfile.TemporaryFile() as request:
        if stop.is_set():
            return "Stopped", "The run was stopped before this agent started."
        if name == "Antigravity" and photos:
            return run_antigravity_images(executable, cwd, payload, photos, stop, TIMEOUT_SECONDS)
        images = photos
        if name == "Codex":
            git = shutil.which("git.exe")
            if git is None:
                return "Unavailable", "Install Git so Codex can run in a temporary repository."
            repository = subprocess.run(
                [git, "init", "--quiet", "--template="], cwd=cwd, capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW, timeout=10,
            )
            if repository.returncode:
                return "Failed", "Git could not initialize Codex’s temporary repository."
            images = []
            for index, photo in enumerate(photos, start=1):
                image = Path(cwd) / f"attachment-{index}.jpg"
                image.write_bytes(photo.data)
                images.append(image)
        request.write(payload.encode("utf-8"))
        request.seek(0)
        with subprocess.Popen(
            agent_command(name, executable, images), cwd=cwd, stdin=request,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            deadline = time.monotonic() + TIMEOUT_SECONDS
            while True:
                if stop.is_set() or time.monotonic() >= deadline:
                    process.kill()
                    process.communicate()
                    if stop.is_set():
                        return "Stopped", "The run was stopped from the launcher."
                    return "Timed out", f"The agent exceeded {TIMEOUT_SECONDS // 60} minutes."
                try:
                    stdout, stderr = process.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    continue

        reply = stdout.strip()
        if reply and (name == "Antigravity" or (name == "Claude Code" and photos)):
            try:
                events = (json.loads(line) for line in reply.splitlines() if line.strip())
                if name == "Antigravity":
                    response = next(event["result"] for event in events if event.get("event") == "result")
                    if response.get("status") != "SUCCESS":
                        return "Failed", response.get("error") or "Antigravity reported an unsuccessful run."
                    reply = (response.get("response") or "").strip()
                else:
                    response = next(event for event in events if event.get("type") == "result")
                    reply = (response.get("result") or "").strip()
                    if response.get("is_error"):
                        return "Failed", reply or "Claude Code reported an unsuccessful run."
            except (json.JSONDecodeError, AttributeError, KeyError, StopIteration):
                return "Failed", f"{name} returned an unexpected response."

        if process.returncode:
            diagnostic = (stderr.strip() or reply)[-1500:]
            return "Failed", f"CLI exited with code {process.returncode}.\n\n{diagnostic}"
        if not reply:
            return "Failed", "The CLI returned an empty reply. Check that it is signed in."
        return "Done", reply


def save_report(vault, mission, handoff_name, assignments, results, photos=()):
    folder = vault / "Missions"
    folder.mkdir(exist_ok=True)
    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H%M%S")
    report = folder / f"Mission {stamp} {uuid.uuid4().hex[:6]}.md"
    sections = [f"# Mission report\n\n{mission}"]
    if handoff_name:
        sections.append(f"Context note: [[Tasks/{Path(handoff_name).stem}]]")
    if photos:
        sections.append("Photo references: " + ", ".join(photo.path.name for photo in photos))
    for name, angle in assignments.items():
        status, reply = results[name]
        sections.append(f"## {name}\n\n**Assignment:** {angle}\n\n**Status:** {status}\n\n{reply}")
    report.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    return report


def prepare_prompts(mission, handoff_name, assignments, photos=()):
    context = "Read Memory.md in the Agent Workspace project."
    if handoff_name:
        context += f" Also read Tasks/{handoff_name}."
    if photos:
        context += " Use the attached photos as reference."
    return {
        name: (
            "Ready to paste",
            f"{context}\n\nMission: {mission}\n\nYour assignment: {angle}. "
            "Reply in this chat with your findings and next steps. Leave shared files unchanged.",
        )
        for name, angle in assignments.items()
    }


class MissionLauncher:
    def __init__(self, window):
        self.window = window
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.assignments = {}
        self.results = {}
        self.report = None
        self.closing = False
        self.photos = []
        self.thumbnail = None

        window.title("Agent Workspace · Mission Launcher")
        window.minsize(810, 590)
        window.geometry("980x660")
        window.configure(background=BG)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.configure_style()

        panel = ttk.Frame(window, padding=24, style="Shell.TFrame")
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        ttk.Label(panel, text="Mission Launcher", style="Heading.TLabel").grid(sticky="w")
        ttk.Label(panel, text="Run Codex, Claude Code, and Antigravity on the same mission.",
                  style="Intro.TLabel").grid(sticky="w", pady=(2, 20))

        columns = ttk.Frame(panel, style="Shell.TFrame")
        columns.grid(sticky="nsew")
        columns.rowconfigure(0, weight=1)
        columns.columnconfigure(0, weight=3, minsize=410)
        columns.columnconfigure(1, weight=2, minsize=310)

        main = ttk.Frame(columns, padding=16, style="Card.TFrame")
        main.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        ttk.Label(main, text="Mission", style="Section.TLabel").grid(sticky="w", pady=(0, 9))
        self.prompt = tk.Text(main, height=7, wrap="word", padx=12, pady=10, borderwidth=0,
                              font=("Segoe UI", 11), background=FIELD, foreground=TEXT,
                              insertbackground=TEXT, selectbackground="#514595", relief="flat")
        self.prompt.grid(sticky="nsew", pady=(0, 12))

        context = ttk.Frame(main, style="Card.TFrame")
        context.grid(sticky="ew", pady=(0, 14))
        context.columnconfigure(1, weight=1)
        ttk.Label(context, text="Handoff note").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.handoff = ttk.Combobox(context, state="readonly", width=24)
        self.handoff.grid(row=0, column=1, sticky="ew")
        self.handoff.configure(postcommand=self.update_tasks)
        self.update_tasks()
        ttk.Label(context, text="Shared memory is included", style="Detail.TLabel").grid(
            row=1, column=1, sticky="w", pady=(5, 0)
        )

        attachments = ttk.Frame(main, style="Card.TFrame")
        attachments.grid(sticky="ew")
        ttk.Label(attachments, text="Photos", style="Section.TLabel").pack(side="left")
        ttk.Button(attachments, text="Add photos…", command=self.add_photos).pack(side="right")
        self.photo_list_frame = ttk.Frame(main, style="Card.TFrame")
        self.photo_list_frame.grid(sticky="ew", pady=(7, 0))
        self.photo_list_frame.columnconfigure(1, weight=1)
        self.preview = ttk.Label(self.photo_list_frame, width=14)
        self.preview.grid(row=0, column=0, sticky="w", padx=(0, 9))
        self.photo_list = tk.Listbox(self.photo_list_frame, height=3, borderwidth=0,
                                     background=FIELD, foreground=TEXT, selectbackground="#514595",
                                     activestyle="none", exportselection=False, font=("Segoe UI", 10))
        self.photo_list.grid(row=0, column=1, sticky="ew")
        self.photo_list.bind("<<ListboxSelect>>", lambda _: self.show_photo())
        ttk.Button(self.photo_list_frame, text="Remove", command=self.remove_photo).grid(
            row=0, column=2, sticky="e", padx=(8, 0)
        )
        self.photo_list_frame.grid_remove()
        self.photo_hint = ttk.Label(main, text="Attach screenshots, sketches, or reference photos.", style="Detail.TLabel")
        self.photo_hint.grid(sticky="w", pady=(6, 0))

        agents_frame = ttk.Frame(columns, padding=16, style="Card.TFrame")
        agents_frame.grid(row=0, column=1, sticky="nsew")
        agents_frame.columnconfigure(1, weight=1)
        ttk.Label(agents_frame, text="Agents", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(agents_frame, text="Give each selected agent its own assignment.", style="Detail.TLabel",
                  wraplength=280).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 13))
        self.options = {}
        for index, (name, (command, angle)) in enumerate(AGENTS.items()):
            row = 2 + index * 3
            executable = agent_executable(command)
            selected = tk.BooleanVar(value=True)
            checkbox = ttk.Checkbutton(agents_frame, text=name, variable=selected)
            checkbox.grid(row=row, column=0, sticky="w")
            state = tk.StringVar(value="CLI found" if executable else f"Install {command}")
            ttk.Label(agents_frame, textvariable=state, style="Detail.TLabel").grid(row=row, column=1, sticky="e")
            assignment = ttk.Entry(agents_frame)
            assignment.insert(0, angle)
            assignment.grid(row=row + 1, column=0, columnspan=2, pady=(5, 16), sticky="ew")
            self.options[name] = selected, assignment, state

        self.status = tk.StringVar(value="Results are saved in Obsidian under Missions.")
        ttk.Label(panel, textvariable=self.status, style="Intro.TLabel", wraplength=740).grid(
            sticky="w", pady=(16, 9)
        )
        actions = ttk.Frame(panel, style="Shell.TFrame")
        actions.grid(sticky="ew")
        self.run_button = ttk.Button(actions, text="Run in parallel", style="Primary.TButton", command=self.start)
        self.run_button.pack(side="left")
        self.stop_button = ttk.Button(actions, text="Stop", state="disabled", command=self.stop.set)
        self.stop_button.pack(side="left", padx=8)
        self.prepare_button = ttk.Button(actions, text="Prepare app prompts", command=self.prepare)
        self.prepare_button.pack(side="left")
        self.open_button = ttk.Button(actions, text="Open report in Obsidian", state="disabled", command=self.open_report)
        self.open_button.pack(side="right")
        self.prompt.focus_set()

    def configure_style(self):
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=PANEL, foreground=TEXT)
        style.configure("Shell.TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("Heading.TLabel", background=BG, font=("Segoe UI", 25, "bold"))
        style.configure("Intro.TLabel", background=BG, foreground=MUTED)
        style.configure("Section.TLabel", font=("Segoe UI", 13, "bold"))
        style.configure("Detail.TLabel", foreground=MUTED)
        style.configure("TEntry", fieldbackground=FIELD, insertcolor=TEXT, bordercolor=FIELD, padding=7,
                        lightcolor=FIELD, darkcolor=FIELD)
        style.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=TEXT, padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
        style.configure("TCheckbutton", indicatorbackground=FIELD, indicatorforeground=BG, padding=(0, 2))
        style.map("TCheckbutton", indicatorbackground=[("selected", ACCENT)])
        style.configure("TButton", background=FIELD, padding=(12, 8), bordercolor=FIELD,
                        lightcolor=FIELD, darkcolor=FIELD)
        style.map("TButton", background=[("active", "#373b51")], foreground=[("disabled", "#777f96")])
        style.configure("Primary.TButton", background=ACCENT, foreground=BG, font=("Segoe UI", 10, "bold"))
        style.map("Primary.TButton", background=[("active", "#c4baff"), ("disabled", FIELD)])

    def add_photos(self):
        paths = filedialog.askopenfilenames(parent=self.window, title="Add reference photos",
                                            filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.gif *.bmp")])
        if not paths:
            return
        errors = []
        existing = {photo.path for photo in self.photos}
        for path in map(Path, paths):
            if path in existing:
                continue
            try:
                self.photos.append(load_photo(path))
            except (OSError, ValueError, ImportError) as exc:
                errors.append(f"{path.name}: {exc}")
        self.refresh_photos()
        if errors:
            messagebox.showerror("Some photos could not be loaded", "\n".join(errors), parent=self.window)

    def remove_photo(self):
        selection = self.photo_list.curselection()
        if selection:
            del self.photos[selection[0]]
            self.refresh_photos()

    def refresh_photos(self):
        self.photo_list.delete(0, tk.END)
        if not self.photos:
            self.photo_list_frame.grid_remove()
            self.photo_hint.grid()
            self.preview.configure(image="")
            self.thumbnail = None
            return
        self.photo_hint.grid_remove()
        self.photo_list_frame.grid()
        for photo in self.photos:
            self.photo_list.insert(tk.END, photo.path.name)
        self.photo_list.selection_set(0)
        self.show_photo()

    def show_photo(self):
        selection = self.photo_list.curselection()
        if selection:
            self.thumbnail = photo_thumbnail(self.photos[selection[0]])
            self.preview.configure(image=self.thumbnail)

    def update_tasks(self):
        self.handoff["values"] = [NO_HANDOFF] + sorted(p.name for p in (VAULT / "Tasks").glob("*.md"))
        if self.handoff.get() not in self.handoff["values"]:
            self.handoff.set(NO_HANDOFF)

    def mission_inputs(self):
        mission = self.prompt.get("1.0", "end-1c").strip()
        selected = {name: entry.get().strip() or "Assess the mission independently"
                    for name, (checked, entry, _) in self.options.items() if checked.get()}
        if not mission or not selected:
            self.status.set("Enter a mission and choose at least one agent.")
            return None
        handoff_name = self.handoff.get()
        handoff_name = handoff_name if handoff_name != NO_HANDOFF else None
        return mission, handoff_name, selected

    def prepare(self):
        inputs = self.mission_inputs()
        if inputs is None:
            return
        mission, handoff_name, selected = inputs
        photos = tuple(self.photos)
        self.write_report(mission, handoff_name, selected, prepare_prompts(*inputs, photos), photos)

    def start(self):
        inputs = self.mission_inputs()
        if inputs is None:
            return
        mission, handoff_name, selected = inputs
        try:
            memory = read_vault_note(VAULT, "Memory.md")
            handoff = read_vault_note(VAULT, Path("Tasks") / handoff_name) if handoff_name else None
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))
            return

        self.mission = mission
        self.handoff_name = handoff_name
        self.assignments = selected
        self.results = {}
        self.run_photos = tuple(self.photos)
        self.stop.clear()
        self.report = None
        self.open_button.state(["disabled"])
        self.run_button.state(["disabled"])
        self.prepare_button.state(["disabled"])
        self.stop_button.state(["!disabled"])
        self.status.set("Running the selected agents on separate copies of the context…")
        for name, angle in selected.items():
            self.options[name][2].set("Running")
            threading.Thread(target=self.worker, args=(name, mission, angle, memory, handoff, self.run_photos),
                             daemon=True).start()
        self.window.after(100, self.poll)

    def worker(self, name, mission, angle, memory, handoff, photos):
        command, _ = AGENTS[name]
        try:
            executable = agent_executable(command)
            if executable:
                result = run_agent(name, executable, mission, angle, memory, handoff, self.stop, photos)
            else:
                result = "Unavailable", f"Install `{command}` and sign in using its official CLI."
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            result = "Failed", str(exc)
        self.events.put((name, result))

    def poll(self):
        while not self.events.empty():
            name, result = self.events.get_nowait()
            self.results[name] = result
            self.options[name][2].set(result[0])
        if len(self.results) < len(self.assignments):
            self.window.after(100, self.poll)
            return
        self.write_report(self.mission, self.handoff_name, self.assignments, self.results, self.run_photos)
        self.run_button.state(["!disabled"])
        self.prepare_button.state(["!disabled"])
        self.stop_button.state(["disabled"])
        if self.closing:
            self.window.destroy()

    def write_report(self, mission, handoff_name, assignments, results, photos=()):
        try:
            self.report = save_report(VAULT, mission, handoff_name, assignments, results, photos)
            self.status.set(f"Saved to Missions/{self.report.name}")
            self.open_button.state(["!disabled"])
        except OSError as exc:
            self.status.set(f"Could not save the mission report. {exc}")
            if self.closing:
                self.closing = False
                messagebox.showerror("Mission report", self.status.get())

    def open_report(self):
        if self.report:
            webbrowser.open("obsidian://open?" + urlencode({"path": str(self.report)}, quote_via=quote))

    def close(self):
        if len(self.results) < len(self.assignments):
            self.closing = True
            self.stop.set()
        else:
            self.window.destroy()


if __name__ == "__main__":
    app = tk.Tk()
    MissionLauncher(app)
    app.mainloop()
