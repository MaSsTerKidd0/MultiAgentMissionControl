"use strict";
/* Mission Control — Projects: each project remembers where it stands and starts the next mission from there.
   Loaded after app.js and features.js. */

const FOLDER_ICON = '<svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
const PJ_STATUS = { active: "Active", paused: "Paused", done: "Done" };

Object.assign(S, {
  projects: [],
  pj: { sel: store.get("pjSel", ""), data: null, dirty: false },
  projectSel: store.get("projectSel", ""),
});

const repoName = (path) => S.repos.find((r) => r.path.toLowerCase() === (path || "").toLowerCase())?.name
  || (path || "").split(/[\\/]/).pop();
const shortDate = (iso) => iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";

/* where a project's work happens: a repository, connected apps, or neither */
const placeOf = (p) => [p.repo ? repoName(p.repo) : "", ...(p.connectors || []).map((c) => c.name)].filter(Boolean);

/* ================= list ================= */
async function loadProjects() {
  try {
    const res = await api("/api/projects");
    S.projects = res.projects;
    $("#projectCount").textContent = S.projects.filter((p) => p.status === "active").length || "";
    if (!S.repos.length) await loadRepos();
    renderProjectList();
    renderProjectSelect();
    if (S.teamInfo) renderTeamPill();
    if (!S.projects.some((p) => p.file === S.pj.sel)) S.pj.sel = S.projects[0]?.file || "";
    if (S.pj.sel && $("#view-projects").classList.contains("active")) await loadProject(S.pj.sel, true);
    else if (!S.pj.sel) $("#projectMain").innerHTML = emptyProjects();
  } catch (e) { toast(e.message, "error"); }
}

function emptyProjects() {
  return `<div class="pj-empty">
    <div class="pj-empty-icon">${FOLDER_ICON}</div>
    <h3>No projects yet</h3>
    <p>A project keeps a summary, the current state and the next step for one piece of work — usually one repository.
       Every mission you start from it gets that context, and its result is logged back, so you always pick up where you left off.</p>
    <button class="btn primary" data-pj="new">+ New project</button></div>`;
}

function renderProjectList() {
  const groups = { active: [], paused: [], done: [] };
  S.projects.forEach((p) => (groups[p.status] || groups.active).push(p));
  $("#projectList").innerHTML = Object.entries(groups).filter(([, list]) => list.length).map(([status, list]) => `
    <div class="pj-group">${PJ_STATUS[status]}</div>
    ${list.map((p) => `
      <button class="pj-item ${p.file === S.pj.sel ? "active" : ""} ${status}" data-project="${esc(p.file)}">
        <div class="pj-item-top"><b>${esc(p.name)}</b>${p.openTasks ? `<span class="nav-count">${p.openTasks}</span>` : ""}</div>
        <small>${esc(p.next ? p.next.replace(/\s+/g, " ") : "No next step set")}</small>
        <span class="pj-item-meta">${p.repo ? `${BRANCH_ICON}${esc(repoName(p.repo))}` : placeOf(p).length ? esc(`Works in ${placeOf(p).join(", ")}`) : "Not connected to an app yet"}${p.updated ? ` · updated ${esc(p.updated)}` : ""}</span>
      </button>`).join("")}`).join("") || `<div class="muted small-note">No projects yet.</div>`;
}

/* composer: "Project" picker next to the handoff note */
function renderProjectSelect() {
  const sel = $("#projectSelect");
  if (!sel) return;
  if (S.projectSel && !S.projects.some((p) => p.file === S.projectSel)) S.projectSel = "";
  sel.innerHTML = `<option value="">No project</option>` + S.projects.filter((p) => p.status !== "done" || p.file === S.projectSel)
    .map((p) => `<option value="${esc(p.file)}" ${p.file === S.projectSel ? "selected" : ""}>${esc(p.name)}</option>`).join("");
  $("#projectPill").classList.toggle("active", !!S.projectSel);
}

/* ================= one project ================= */
async function loadProject(file, quiet) {
  S.pj.sel = file;
  store.set("pjSel", file);
  renderProjectList();
  if (!quiet || !S.pj.data || S.pj.data.file !== file) $("#projectMain").innerHTML = `<div class="empty"><span class="spinner"></span> Reading project…</div>`;
  try {
    S.pj.data = await api(`/api/projects/${encodeURIComponent(file)}`);
    S.pj.dirty = false;
    renderProject();
  } catch (e) { $("#projectMain").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

function renderProject() {
  const p = S.pj.data;
  if (!p) return;
  const last = p.missions[0];
  const openTasks = p.tasks.filter((t) => t.status !== "done");
  const agents = p.agents.map(agentById).filter(Boolean);
  $("#projectMain").innerHTML = `
    <header class="pj-head">
      <div class="pj-title">
        <h2>${esc(p.name)}</h2>
        <div class="pj-meta">
          <select class="pj-status ${p.status}" data-pj-status title="Project status">${Object.entries(PJ_STATUS).map(([k, v]) => `<option value="${k}" ${k === p.status ? "selected" : ""}>${v}</option>`).join("")}</select>
          ${p.repo ? `<span class="chip mc" title="${esc(p.repo)}">${BRANCH_ICON}${p.mode === "build" ? "Builds in" : "Advises on"} ${esc(repoName(p.repo))}</span>` : p.connectors?.length ? "" : `<span class="chip plain">Not connected to an app yet</span>`}
          ${(p.connectors || []).map((c) => `<span class="chip mc">${esc(c.name)} · ${esc(connectorRule(c))}</span>`).join("")}
          ${agents.length ? agents.map((a) => `<span class="chip" style="--agent:${a.color}"><span class="mini">${esc(a.name[0])}</span>${esc(a.name)}</span>`).join("") : `<span class="chip plain">Agents: your current selection</span>`}
        </div>
      </div>
      <div class="pj-actions">
        <button class="btn ghost" data-pj="edit">Settings</button>
        <button class="btn ghost" data-pj="brief" title="See exactly what the agents receive">What agents get</button>
        <button class="btn ghost" data-pj="obsidian">Open note</button>
        <button class="btn primary" data-pj="continue" title="Open a mission with this project's next step, repository and agents">
          <svg viewBox="0 0 24 24"><path d="M7 4v16l13-8z"/></svg>Continue</button>
      </div>
    </header>

    <div class="section-title">Pick up where you left off</div>
    <div class="pj-resume">
      <section class="pj-card pj-next">
        <h3>Next step</h3>
        <textarea data-field="next" rows="4" placeholder="What should happen next? This becomes the mission when you press Continue.">${esc(p.next)}</textarea>
        <footer><span class="muted small-note">Saved in the project note</span><span class="spacer"></span>
          <button class="btn small primary" data-pj="save" hidden>Save</button></footer>
      </section>

      <section class="pj-card">
        <h3>Last mission</h3>
        ${last ? `
          <div class="pj-last-top"><span class="status ${statusClass(last.status === "done" ? "Done" : last.status === "partial" ? "Partial" : last.status)}"><i></i>${esc(last.status)}</span>
            <span class="muted">${esc(shortDate(last.date))}</span><span class="spacer"></span>
            <button class="btn small ghost" data-open-mission="${esc(last.file)}">Report</button></div>
          <p class="pj-mission">${esc(last.mission)}</p>
          ${last.outcome ? `<div class="pj-outcome"><small>${esc(last.outcomeFrom || "Outcome")}</small><div class="md">${md(last.outcome)}</div></div>
            <footer><span class="spacer"></span><button class="btn small ghost" data-pj="use-outcome" title="Copy this into Next step so you can edit it">Use as next step</button></footer>` : ""}`
        : `<div class="pj-none">No missions yet. Press <b>Continue</b> to start the first one.</div>`}
      </section>

      <section class="pj-card">
        <h3>${p.repo ? "Repository" : "Where the work happens"}</h3>
        ${gitCardHTML(p)}
      </section>

      <section class="pj-card">
        <h3>Open tasks <span class="muted">${openTasks.length || ""}</span></h3>
        ${openTasks.length ? `<div class="pj-tasks">${openTasks.map((t) => `
          <div class="pj-task"><span class="status ${statusClass(t.status)}"><i></i>${esc(t.status)}</span>
            <button class="link" data-open-task="${esc(t.file)}">${esc(t.title)}</button><span class="spacer"></span>
            ${ownerChip(t.owner)}${agentByOwner(t.owner) ? `<button class="card-run" data-pj-run-task="${esc(t.file)}" title="Run with ${esc(agentByOwner(t.owner).name)}"><svg viewBox="0 0 24 24"><path d="M7 4v16l13-8z"/></svg>Run</button>` : ""}
          </div>`).join("")}</div>` : `<div class="pj-none">No open tasks.</div>`}
        <footer><span class="spacer"></span><button class="btn small ghost" data-pj="new-task">+ Task</button></footer>
      </section>
    </div>

    <div class="section-title">Project note</div>
    <div class="pj-notes">
      ${[["summary", "Summary", "What is this project and what does done look like?"],
         ["state", "Current state", "What works, what doesn't, what was decided."],
         ["notes", "Notes", "Constraints, conventions, links — anything agents should know."]].map(([key, label, ph]) => `
        <label class="field"><span>${label}</span><textarea data-field="${key}" rows="${key === "notes" ? 3 : 4}" placeholder="${ph}">${esc(p[key] || "")}</textarea></label>`).join("")}
      <footer><span class="muted small-note">Every mission started from this project sends these, the next step, the last 3 outcomes and the open tasks to each agent.</span>
        <span class="spacer"></span><button class="btn primary" data-pj="save" hidden>Save changes</button></footer>
    </div>

    <div class="section-title">Missions <span class="muted">${p.missions.length || ""}</span></div>
    <div class="pj-history">${p.missions.length ? p.missions.map((m) => `
      <button class="pj-hist" data-open-mission="${esc(m.file)}">
        <span class="status ${statusClass(m.status === "done" ? "Done" : m.status === "partial" ? "Partial" : m.status)}"><i></i>${esc(m.status)}</span>
        <span class="pj-hist-text">${esc(m.mission)}</span>
        <span class="muted">${esc(shortDate(m.date))}</span></button>`).join("")
      : `<div class="pj-none">Missions started from this project will be listed here.</div>`}</div>`;
}

function gitCardHTML(p) {
  if (!p.repo) return `${p.connectors?.length
    ? p.connectors.map((c) => `<div class="pj-git-row"><b>${esc(c.name)}</b><span class="muted">${esc(connectorRule(c))}</span></div>`).join("")
    : `<div class="pj-none">Nothing connected yet, so agents only make files and give advice. Connect an app such as a game editor or 3D program, or add a repository in <b>Settings</b>.</div>`}
    <footer><span class="spacer"></span><button class="btn small ghost" data-pj="apps">${p.connectors?.length ? "Change" : "Connect an app"}</button></footer>`;
  const g = p.git;
  if (!g) return `<div class="pj-none">Reading…</div>`;
  if (g.error) return `<div class="pj-none">${esc(g.error)}</div>`;
  const sync = g.upstream ? (g.ahead || g.behind ? `${g.ahead ? `↑${g.ahead}` : ""} ${g.behind ? `↓${g.behind}` : ""}`.trim() : "in sync") : "no upstream";
  return `
    <div class="pj-git-row">${BRANCH_ICON}<code>${esc(g.branch)}</code><span class="muted">${esc(sync)}</span></div>
    <div class="pj-git-row ${g.changes ? "warn" : ""}">${g.changes ? `${g.changes} uncommitted file${g.changes === 1 ? "" : "s"}` : "Working tree clean"}</div>
    ${g.last ? `<div class="pj-git-row muted">Last commit <code>${esc(g.last.sha)}</code> ${esc(g.last.subject)} · ${esc(g.last.when)}</div>` : ""}
    ${g.pending.length ? `<div class="pj-pending"><small>Agent branches waiting for review</small>
      ${g.pending.slice(0, 5).map((b) => `<div class="pj-git-row"><span class="chip mc">${esc(b.name)}</span><span class="muted">${esc(b.when)}</span></div>`).join("")}</div>` : ""}
    <footer><span class="spacer"></span><button class="btn small ghost" data-pj="git">Open in Git</button></footer>`;
}

/* ================= actions ================= */
function collectFields() {
  const fields = {};
  $$("#projectMain [data-field]").forEach((el) => { fields[el.dataset.field] = el.value; });
  return fields;
}

async function saveProject(fields, quiet) {
  const p = S.pj.data;
  try {
    S.pj.data = await api(`/api/projects/${encodeURIComponent(p.file)}`, { method: "PATCH", body: fields });
    S.pj.dirty = false;
    renderProject();
    if (!quiet) toast("Project saved", "ok");
  } catch (e) { toast(e.message, "error"); }
}

function pickProject(file) {
  S.projectSel = file;
  store.set("projectSel", file);
  renderProjectSelect();
  renderTeamPill(); // a project brings its own connectors
}

async function continueProject() {
  const p = S.pj.data;
  if (S.pj.dirty) await saveProject(collectFields(), true);
  if (runActive()) { toast("A mission is running — open the Mission screen to follow it", "error"); return; }
  pickProject(p.file);
  if (p.connectors?.length && !p.repo) applyMissionMode("boss");  // live apps need one editor, and that is the boss's way of working
  const input = $("#missionInput");
  input.value = (S.pj.data.next || "").trim();
  input.dispatchEvent(new Event("input"));
  const repoSel = $("#repoSelect");
  const wanted = p.mode === "build" && p.repo ? S.repos.find((r) => r.path.toLowerCase() === p.repo.toLowerCase())?.path || "" : "";
  if (p.mode === "build" && p.repo && !wanted) toast("Add this project's repository on the Git screen to build in it", "error");
  repoSel.value = wanted;
  repoSel.dispatchEvent(new Event("change"));
  const usable = p.agents.filter((id) => agentById(id)?.found);
  if (usable.length) {
    S.selected = new Set(usable);
    store.set("selected", [...S.selected]);
    renderToggles();
  }
  renderLanes();
  setView("mission");
  if (typeof autosize === "function") autosize();
  input.focus();
  toast(input.value ? `Continuing ${p.name}: review the next step, then Run` : `Write the next step for ${p.name}, then Run`, "ok");
}

function projectModal(existing) {
  const p = existing || { name: "", summary: "", next: "", repo: "", mode: "build", agents: [], status: "active" };
  openModal(`
    <form class="modal wide" id="projectForm">
      <h2>${existing ? "Project settings" : "New project"}</h2>
      <p>${existing ? "Change where this project builds and which agents it uses." : "A project is a note in Projects/ that remembers where the work stands."}</p>
      <div class="field"><label>Name</label><input name="name" value="${esc(p.name)}" required placeholder="e.g. Mission Control, Website redesign"></div>
      ${existing ? "" : `
      <div class="field"><label>Summary</label><textarea name="summary" rows="3" placeholder="What is it, and what does done look like?">${esc(p.summary)}</textarea></div>
      <div class="field"><label>First step</label><textarea name="next" rows="2" placeholder="What should the agents do first?">${esc(p.next)}</textarea></div>`}
      <div class="field-row">
        <div class="field"><label>Repository</label><select name="repo">
          <option value="">None — agents only advise</option>
          ${S.repos.map((r) => `<option value="${esc(r.path)}" ${r.path.toLowerCase() === (p.repo || "").toLowerCase() ? "selected" : ""}>${esc(r.name)}</option>`).join("")}
        </select><small class="muted">Not listed? Add it on the Git screen first.</small></div>
        <div class="field"><label>Missions</label><select name="mode">
          <option value="build" ${p.mode === "build" ? "selected" : ""}>Build — each agent edits its own branch</option>
          <option value="advise" ${p.mode === "advise" ? "selected" : ""}>Advise — agents only answer</option>
        </select></div>
      </div>
      <div class="field"><label>Agents for this project</label>
        <div class="pj-agent-picks">${S.agents.map((a) => `<label class="pick" style="--agent:${a.color}"><input type="checkbox" name="agents" value="${a.id}" ${p.agents.includes(a.id) ? "checked" : ""} ${a.found ? "" : "disabled"}><span class="mini">${esc(a.name[0])}</span>${esc(a.name)}</label>`).join("")}</div>
        <small class="muted">None picked: Continue keeps your current agent selection.</small></div>
      <footer><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary">${existing ? "Save" : "Create project"}</button></footer>
    </form>`);
  const form = $("#projectForm");
  form.name.focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { name: form.name.value.trim(), repo: form.repo.value, mode: form.mode.value,
      agents: [...form.querySelectorAll("[name=agents]:checked")].map((x) => x.value) };
    if (!existing) Object.assign(body, { summary: form.summary.value, next: form.next.value });
    try {
      const saved = existing
        ? await api(`/api/projects/${encodeURIComponent(existing.file)}`, { method: "PATCH", body })
        : await api("/api/projects", { body });
      closeModal();
      S.pj.sel = saved.file;
      store.set("pjSel", saved.file);
      await loadProjects();
      await loadProject(saved.file, true);
      toast(existing ? "Project saved" : `Created ${saved.name}`, "ok");
    } catch (err) { toast(err.message, "error"); }
  });
}

function newProjectTask() {
  const p = S.pj.data;
  openModal(`
    <form class="modal" id="pjTaskForm">
      <h2>New task in ${esc(p.name)}</h2>
      <p>The task note is linked to this project, so running it brings the project's context along.</p>
      <div class="field"><label>Title</label><input name="title" required></div>
      <div class="field"><label>Goal</label><textarea name="goal" rows="3"></textarea></div>
      <div class="field"><label>Owner</label><select name="owner">${peopleOptions("unassigned")}</select></div>
      <footer><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary">Create task</button></footer>
    </form>`);
  const form = $("#pjTaskForm");
  form.title.focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/tasks", { body: { title: form.title.value.trim(), goal: form.goal.value.trim(), owner: form.owner.value,
        project: p.stem } });
      closeModal();
      await loadTasks();
      await loadProject(p.file, true);
      toast("Task created", "ok");
    } catch (err) { toast(err.message, "error"); }
  });
}

async function showBrief() {
  try {
    const { context } = await api(`/api/projects/${encodeURIComponent(S.pj.data.file)}/context`);
    openModal(`<div class="modal wide"><h2>What every agent receives</h2>
      <p>Sent with each mission started from this project, after the mission text and shared memory.</p>
      <div class="pj-brief md">${md(context)}</div>
      <footer><button class="btn primary" data-close>Close</button></footer></div>`);
  } catch (e) { toast(e.message, "error"); }
}

/* ================= wiring ================= */
(function wireProjects() {
  $("#newProjectBtn").addEventListener("click", () => projectModal());
  $("#projectSelect").addEventListener("change", (e) => {
    pickProject(e.target.value);
  });
  const view = $("#view-projects");
  view.addEventListener("input", (e) => {
    if (!e.target.matches("[data-field]")) return;
    S.pj.dirty = true;
    $$("#projectMain [data-pj=save]").forEach((b) => { b.hidden = false; });
  });
  view.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "s" && S.pj.dirty) { e.preventDefault(); saveProject(collectFields()); }
  });
  view.addEventListener("change", (e) => {
    if (e.target.matches("[data-pj-status]")) saveProject({ status: e.target.value }).then(loadProjects);
  });
  view.addEventListener("click", async (e) => {
    const item = e.target.closest("[data-project]");
    if (item) {
      if (S.pj.dirty && !confirm("Discard unsaved changes to this project?")) return;
      return loadProject(item.dataset.project);
    }
    const om = e.target.closest("[data-open-mission]");
    if (om) { setView("history"); return openMission(om.dataset.openMission); }
    const ot = e.target.closest("[data-open-task]");
    if (ot) return openTask(ot.dataset.openTask);
    const rt = e.target.closest("[data-pj-run-task]");
    if (rt) {
      if (!S.tasks.some((t) => t.file === rt.dataset.pjRunTask)) await loadTasks();
      const p = S.pj.data;
      const repo = p.mode === "build" && p.repo ? S.repos.find((r) => r.path.toLowerCase() === p.repo.toLowerCase())?.path || null : null;
      return runTask(rt.dataset.pjRunTask, { repo });
    }
    const b = e.target.closest("[data-pj]");
    if (!b) return;
    const p = S.pj.data;
    switch (b.dataset.pj) {
      case "new": return projectModal();
      case "continue": return continueProject();
      case "save": return saveProject(collectFields());
      case "edit": return projectModal(p);
      case "apps": pickProject(p.file); if (!S.teamInfo) await loadTeamInfo(); return teamModal();
      case "brief": if (S.pj.dirty) await saveProject(collectFields(), true); return showBrief();
      case "new-task": return newProjectTask();
      case "obsidian": return api("/api/open", { body: { path: `Projects/${p.file}` } }).catch((err) => toast(err.message, "error"));
      case "use-outcome": {
        const box = $("#projectMain [data-field=next]");
        box.value = p.missions[0]?.outcome || "";
        box.dispatchEvent(new Event("input", { bubbles: true }));
        box.focus();
        return;
      }
      case "git":
        S.git.tab = "branches";
        setView("git");
        return selectRepo(S.repos.find((r) => r.path.toLowerCase() === p.repo.toLowerCase())?.path || p.repo);
    }
  });
  window.addEventListener("beforeunload", (e) => { if (S.pj.dirty) { e.preventDefault(); e.returnValue = ""; } });
  loadProjects();
})();
