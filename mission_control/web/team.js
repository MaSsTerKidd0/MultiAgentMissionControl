"use strict";
/* Mission Control — Boss missions: pick one model as the boss; it plans, gives jobs to the others and checks them.
   Loaded after app.js and features.js. */

const IMG_FILE = /\.(png|jpe?g|webp|gif)$/i;
const PHASES = { talking: "Reading your message", planning: "Making the plan", approval: "Waiting for your OK", review: "Waiting for your review", working: "Team at work",
  reviewing: "Checking the work", saving: "Saving", finished: "Finished" };

Object.assign(S, {
  missionMode: store.get("missionMode", "boss"),
  team: { boss: { agent: "claude", model: "", effort: "" }, members: {}, connectors: {}, floors: {}, web: true, browser: true, approve: true, review: "app",
    minutes: 20, budget: "", rounds: 3, helpers: 1, ...store.get("team", {}) },
  teamInfo: null,
  talkPics: [],
});
const saveTeam = () => { store.set("team", S.team); renderTeamPill(); };
const workerInfo = (id) => id === "images"
  ? { id, name: S.teamInfo?.images.name || "Nano Banana", color: S.teamInfo?.images.color || "#a8841a", found: !!agentById("antigravity")?.found, models: [] }
  : agentById(id) || { id, name: id, color: "var(--faint)", found: false, models: [] };
const teamWorkers = () => [...S.agents.map((a) => a.id), "images"].map(workerInfo);
const memberOf = (id) => ({ on: true, role: S.teamInfo?.roles[id] || "", model: "", ...(S.team.members[id] || {}) });
const floorOf = (id) => S.team.floors[id] ?? S.teamInfo?.floor ?? 10;  // percent of the plan left under which it gets no new jobs
const teamBusy = (id) => (S.run.jobs || []).find((j) => isLive(j.status) && j.status === "Running" && (j.worker === id || (j.worker === "images" && id === "antigravity")))
  || (S.run.boss?.agent === id && S.run.boss.status === "Running" ? S.run.boss : null);

/* A project keeps its own connector choices in its note; without a project they are kept in this window. */
const teamProject = () => (S.projects || []).find((p) => p.file === S.projectSel) || null;

/* the same connector can be set up in several CLIs; show it once */
function teamConnectors() {
  const seen = new Map();
  for (const c of S.connectors.filter((x) => x.enabled)) if (!seen.has(c.name.toLowerCase())) seen.set(c.name.toLowerCase(), c);
  const own = teamProject()?.connectors;
  return [...seen.values()].map((c) => {
    const mine = own?.find((x) => x.name.toLowerCase() === c.name.toLowerCase());
    const saved = own ? { on: !!mine, ...mine } : S.team.connectors[c.name] || {};
    // older versions kept a list of agents that had full access
    const editor = saved.editor || (saved.agents?.length === 1 ? saved.agents[0] : saved.agents?.length > 1 ? "everyone" : "boss");
    return { ...c, on: !!saved.on, editor, look: saved.look !== false };
  });
}

let projectSave = null;
function setConnector(name, change) {
  const next = teamConnectors().map((c) => c.name === name ? { ...c, ...change } : c);
  const project = teamProject();
  if (!project) {
    const c = next.find((x) => x.name === name);
    S.team.connectors[name] = { on: c.on, editor: c.editor, look: c.look };
    return saveTeam();
  }
  project.connectors = next.filter((c) => c.on).map(({ name: n, editor, look }) => ({ name: n, editor, look }));
  renderTeamPill();
  clearTimeout(projectSave);
  projectSave = setTimeout(() => api(`/api/projects/${encodeURIComponent(project.file)}`, { method: "PATCH", body: { connectors: project.connectors } })
    .catch((e) => toast(e.message, "error")), 400);
}

/* several agents may edit an app in turn: "everyone", or their ids joined by "+". The boss is always one of them. */
const isShared = (editor) => editor === "everyone" || editor.includes("+");
const mayEdit = (editor, id) => editor === "everyone" || id === S.team.boss.agent || editor.split("+").includes(id);
const connectorRule = (c) => {
  const several = c.editor.includes("+") ? `${c.editor.split("+").map((x) => x === "boss" ? "the boss" : agentById(x)?.name || x).join(", ")} edit in turn` : "";
  const who = several || { boss: "the boss edits", everyone: "everyone edits in turn", nobody: "nobody edits" }[c.editor] || `${agentById(c.editor)?.name || c.editor} edits`;
  return `${who}${c.look && c.editor !== "everyone" ? ", others look" : ""}`;
};

/* ================= composer ================= */
function applyMissionMode(mode) {
  S.missionMode = mode;
  store.set("missionMode", mode);
  $("#view-mission").classList.toggle("boss-mode", mode === "boss");
  $$("#missionMode button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === mode); b.setAttribute("aria-pressed", b.dataset.mode === mode); });
  $("#missionLead").textContent = mode === "boss"
    ? "Pick a boss and say what you want. The boss gives jobs to the other models and checks their work."
    : "Every agent you turn on answers the same mission from its own angle.";
  $("#missionInput").placeholder = mode === "boss" ? "What do you want made?  Drop, paste or attach images…" : "What should the agents work on?  Drop, paste or attach images…";
}

function renderBossSelect() {
  const sel = $("#bossSelect");
  const { agent, model } = S.team.boss;
  const value = `${agent}|${model}`;
  const groups = S.agents.filter((a) => a.found).map((a) => {
    const dflt = a.models?.find((m) => m.id === a.defaultModel)?.label;
    const options = [["", `${a.name} · ${dflt || "default model"}`], ...(a.models || []).map((m) => [m.id, `${a.name} · ${m.label}`])];
    if (a.id === agent && model && !options.some(([id]) => id === model)) options.push([model, `${a.name} · ${model}`]);
    return `<optgroup label="${esc(a.name)}">${options.map(([id, label]) =>
      `<option value="${esc(`${a.id}|${id}`)}" ${`${a.id}|${id}` === value ? "selected" : ""}>${esc(label)}</option>`).join("")}</optgroup>`;
  }).join("");
  sel.innerHTML = groups || `<option>${S.agents.length ? "No agents found" : "Finding agents…"}</option>`;
  renderTeamPill();
}

function renderTeamPill() {
  const on = teamWorkers().filter((w) => w.found && (memberOf(w.id).on || w.id === S.team.boss.agent));
  const tools = teamConnectors().filter((c) => c.on);
  $("#teamPillText").textContent = !S.agents.length ? "Team & tools" : `${on.length} on the team · ${tools.length ? tools.map((c) => c.name).join(", ") : "no connectors"}`;
  $("#teamPill").classList.toggle("active", tools.length > 0);
}

function teamPayload(mission) {
  const members = {};
  for (const w of teamWorkers()) { const m = memberOf(w.id); if (w.found && m.on) members[w.id] = m; }
  return { mission, boss: S.team.boss, members, web: S.team.web, browser: S.team.browser, approve: S.team.approve, review: S.team.review, minutes: S.team.minutes,
    floors: Object.fromEntries(S.agents.map((a) => [a.id, floorOf(a.id)])),
    budget: S.team.budget || null, rounds: S.team.rounds, helpers: S.team.helpers,
    connectors: teamConnectors().filter((c) => c.on).map((c) => ({ id: c.id, editor: c.editor, look: c.look })),
    photos: S.photos.map((p) => p.id), project: S.projectSel || null, repo: S.repoSel || null };
}

async function startTeamRun() {
  const mission = $("#missionInput").value.trim();
  if (!mission) { toast("Write a mission first", "error"); $("#missionInput").focus(); return; }
  if (S.photos.some((p) => p.loading)) { toast("Photos are still uploading — one moment"); return; }
  if (runActive()) { toast("A mission is already running", "error"); return; }
  if (!S.agents.length) { toast("Still finding your agents — one moment"); return; }  // the team would be the boss alone
  $("#runBtn").disabled = true;
  try {
    const snap = await api("/api/team/run", { body: teamPayload(mission) });
    if (S.run?.id !== snap.id) S.run = snap;
    renderRun();
  } catch (e) { toast(e.message, "error"); } finally { $("#runBtn").disabled = runActive(); }
}

/* ================= team & tools ================= */
function teamModal() {
  const conns = teamConnectors();
  openModal(`
    <div class="modal wide" id="teamModal" role="dialog" aria-label="Team and tools">
      <h2>Team and tools</h2>
      <p>The boss chooses from these for each job. Your choices are kept for next time.</p>
      <div class="section-title">Workers</div>
      <div class="tm-rows">${teamWorkers().map((w) => {
        const m = memberOf(w.id), boss = w.id === S.team.boss.agent;
        return `<div class="tm-row" style="--agent:${w.color}">
          <label class="pick"><input type="checkbox" data-tm-on="${w.id}" ${w.found && (m.on || boss) ? "checked" : ""} ${w.found && !boss ? "" : "disabled"}>
            <span class="mini">${esc(w.name[0])}</span><b>${esc(w.name)}</b>${boss ? `<span class="chip mc">Boss</span>` : w.found ? "" : `<span class="chip plain">Not installed</span>`}</label>
          <input data-tm-role="${w.id}" value="${esc(m.role)}" maxlength="300" aria-label="What ${esc(w.name)} is good at" ${w.found ? "" : "disabled"}>
          ${w.id === "images" ? `<span class="muted small-note">Makes picture files</span>` : `<select data-tm-model="${w.id}" aria-label="Model for ${esc(w.name)}" ${w.found ? "" : "disabled"}>
            <option value="">Boss picks the model</option>${(w.models || []).map((x) => `<option value="${esc(x.id)}" ${x.id === m.model ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</select>`}
          ${w.id === "images" ? `<span class="muted small-note">Uses Antigravity's plan</span>` : `<label class="tm-floor">${leftHTML(w.id)}<span>stop under</span>
            <input type="number" min="0" max="90" data-tm-floor="${w.id}" value="${esc(floorOf(w.id))}" aria-label="Give ${esc(w.name)} no new jobs under this percent" ${w.found ? "" : "disabled"}><span>%</span></label>`}
        </div>`; }).join("")}</div>
      <p class="small-note muted">The boss sees how much of each plan is left and gives small jobs to a worker that is low. Under your number, a worker gets no new jobs; one it already started is finished. 0 means never stop.</p>
      <div class="section-title">Connectors</div>
      ${conns.length ? `<div class="tm-rows">${conns.map((c) => `
        <div class="tm-row uses ${c.on ? "" : "off"}">
          <label class="pick"><input type="checkbox" data-tm-conn="${esc(c.name)}" ${c.on ? "checked" : ""}><b>${esc(c.name)}</b></label>
          <select data-tm-editor="${esc(c.name)}" aria-label="Who may change things in ${esc(c.name)}">${[["boss", "The boss edits"], ...S.agents.map((a) => [a.id, `${a.name} edits`]), ["everyone", "Whoever makes it puts it in"], ["nobody", "Nobody edits"]]
            .map(([v, l]) => `<option value="${v}" ${v === (isShared(c.editor) ? "everyone" : c.editor) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
          <label class="pick"><input type="checkbox" data-tm-look="${esc(c.name)}" ${c.look ? "checked" : ""}>Others may look<small>${lookNote(c)}</small></label>
          <div class="tm-who" ${isShared(c.editor) ? "" : "hidden"}><span class="muted">May edit, one at a time:</span>${S.agents.map((a) => { const boss = a.id === S.team.boss.agent;
            return `<label class="pick"><input type="checkbox" data-tm-may="${esc(c.name)}" value="${a.id}" ${mayEdit(c.editor, a.id) ? "checked" : ""} ${boss ? "disabled" : ""}>${esc(a.name)}</label>`; }).join("")}
            <small class="muted">The boss checks the app after each change, before the next one starts.</small></div>
        </div>`).join("")}</div>
        <p class="small-note muted">Changes in a connected app are real. With one editor, the others hand in research, models and code, and the editor decides what goes in and where. Looking is limited to the tools the app itself marks as read-only.${teamProject() ? ` These choices are saved in the project <b>${esc(teamProject().name)}</b>.` : ""}</p>`
        : `<p class="small-note muted">No connectors found. Add one on the Connectors screen.</p>`}
      <div class="section-title">Skills</div>
      <p class="tm-skills">${S.teamInfo?.skillsOn ?? "?"} skills are on. For every job, the worker sees the few that fit and picks what to use. <button type="button" class="link" data-tm-skills>Open the Skills list</button></p>
      <div class="section-title">How it runs</div>
      <label class="pick"><input type="checkbox" data-tm-opt="approve" ${S.team.approve ? "checked" : ""}>Show me the plan before work starts</label>
      <label class="pick tm-review"><span>Wait for my review</span><select data-tm-opt="review">${[["app", "after a round that changed a connected app"], ["always", "after every round"], ["never", "never"]].map(([v, l]) =>
        `<option value="${v}" ${v === S.team.review ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="pick"><input type="checkbox" data-tm-opt="web" ${S.team.web ? "checked" : ""}>Workers may search the web</label>
      <label class="pick"><input type="checkbox" data-tm-opt="browser" ${S.team.browser && S.teamInfo?.browser !== false ? "checked" : ""} ${S.teamInfo?.browser === false ? "disabled" : ""}>…and open pages in a browser I can watch${S.teamInfo?.browser === false ? `<small>needs Microsoft Edge</small>` : ""}</label>
      <div class="tm-limits">
        <label class="field"><span>Minutes per job</span><input type="number" min="1" max="120" data-tm-opt="minutes" value="${esc(S.team.minutes)}"></label>
        <label class="field"><span>Rounds of work</span><input type="number" min="1" max="5" data-tm-opt="rounds" value="${esc(S.team.rounds)}"></label>
        <label class="field"><span>Workers may get helpers</span><select data-tm-opt="helpers">${[[0, "No"], [1, "Yes, when they decide to"], [2, "Yes, and helpers may too"]].map(([v, l]) =>
          `<option value="${v}" ${v === S.team.helpers ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="field"><span>Budget in $ (Claude only)</span><input type="number" min="0.05" max="100" step="0.05" placeholder="none" data-tm-opt="budget" value="${esc(S.team.budget)}"></label>
      </div>
      <footer><button class="btn primary" data-close>Done</button></footer>
    </div>`);
}

function leftHTML(id) {
  const tight = quotaLeft(id);
  return tight ? `<b class="${tight.low ? "warn" : ""}" title="${esc(tight.window)} limit">${tight.left}% left</b>` : `<b class="muted">not known</b>`;
}

/* what the user wants to know before starting: is there enough left for this plan? */
function planLeftHTML(run) {
  const agents = [...new Set([run.boss.agent, ...run.jobs.map((j) => j.worker === "images" ? "antigravity" : j.worker)])];
  const known = agents.filter(quotaLeft);
  return known.length ? `<p class="tr-left">Left of your plans: ${known.map((id) => `<span>${esc(workerInfo(id).name)} ${leftHTML(id)}</span>`).join("")}</p>` : "";
}

function lookNote(c) {
  const tools = S.teamInfo?.connectorLook?.[c.name];
  return !tools ? "" : tools.length ? `${tools.length} look-only tools` : "it marks none, so only the editor gets in";
}

function onTeamInput(e) {
  const t = e.target, d = t.dataset;
  const member = (id, change) => { S.team.members[id] = { ...memberOf(id), ...change }; };
  if (d.tmOn) member(d.tmOn, { on: t.checked });
  else if (d.tmRole) member(d.tmRole, { role: t.value });
  else if (d.tmFloor) {
    if (t.value === "") delete S.team.floors[d.tmFloor];
    else S.team.floors[d.tmFloor] = Math.max(0, Math.min(90, Math.round(Number(t.value))));
  } else if (d.tmModel) member(d.tmModel, { model: t.value });
  else if (d.tmConn) { t.closest(".tm-row").classList.toggle("off", !t.checked); return setConnector(d.tmConn, { on: t.checked }); }
  else if (d.tmEditor) {
    const who = t.closest(".tm-row").querySelector(".tm-who");
    who.hidden = t.value !== "everyone";
    who.querySelectorAll("input").forEach((x) => { x.checked = true; });
    return setConnector(d.tmEditor, { editor: t.value });
  } else if (d.tmMay) {
    const boxes = [...t.closest(".tm-who").querySelectorAll("input")];
    const on = boxes.filter((x) => x.checked).map((x) => x.value === S.team.boss.agent ? "boss" : x.value);
    if (on.length < 2) { t.checked = true; return toast("At least one other worker has to stay. Choose “The boss edits” for the boss alone."); }
    return setConnector(d.tmMay, { editor: on.length === boxes.length ? "everyone" : on.join("+") });
  }
  else if (d.tmLook) return setConnector(d.tmLook, { look: t.checked });
  else if (d.tmOpt) S.team[d.tmOpt] = t.type === "checkbox" ? t.checked : t.value === "" ? "" : d.tmOpt === "review" ? t.value : Number(t.value);
  else return;
  saveTeam();
}

/* ================= the running mission ================= */
const jobTime = (j) => j.started ? fmtSecs((j.ended || Date.now() / 1000) - j.started) : "";
const fileUrl = (path) => vaultImg(`${S.run.folder}/${path}`);

function bossCardHTML(run) {
  const a = workerInfo(run.boss.agent);
  const model = run.boss.model ? a.models?.find((m) => m.id === run.boss.model)?.label || run.boss.model : "default model";
  const thinking = { planning: "Reading the mission and splitting it into jobs…", reviewing: "Looking at what the team delivered…", talking: "Reading your message…" }[run.phase];
  const live = runActive() && thinking;
  const last = run.boss.activity[run.boss.activity.length - 1];
  return `
    <article class="tr-boss" style="--agent:${a.color}">
      <header><span class="avatar">${esc(a.name[0])}</span>
        <div class="lane-title"><b>${esc(a.name)} is the boss</b><small>${esc(model)}</small></div>
        <span class="spacer"></span><span data-boss-usage>${usageHTML(run.boss.usage)}</span></header>
      ${live ? `<div class="tr-live"><span class="spinner"></span><span>${thinking}</span><small class="muted" data-boss-activity>${esc(last || "")}</small></div>` : ""}
      ${run.summary && !run.chat.length ? `<p class="tr-summary">${esc(run.summary)}</p>` : ""}
      ${chatHTML(run)}
      ${run.summary && run.chat.length && run.phase === "approval" && runActive() ? `<p class="tr-summary">${esc(run.summary)}</p>` : ""}
      ${run.notes.length ? `<details class="tr-notes" ${run.phase === "approval" ? "open" : ""}><summary>Mission Control changed ${run.notes.length} thing${run.notes.length === 1 ? "" : "s"} in the plan</summary><ul>${run.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></details>` : ""}
      ${run.phase === "approval" && runActive() ? `${planLeftHTML(run)}
        <div class="tr-approve"><textarea id="planChange" rows="2" aria-label="What should change in the plan" placeholder="Want something different? Write it here and press Change the plan."></textarea>
          <div><button class="btn ghost" data-team-decide="change">Change the plan</button><button class="btn primary" data-team-decide="go">Start the team</button></div></div>` : ""}
      ${run.phase === "review" && runActive() ? `<div class="tr-review"><div><b>Your turn: try what the team made${run.round > 1 || run.rounds > 1 ? ` in round ${run.round}` : ""}.</b>
        <span>If it is good, let the boss go on. If not, write below what should change.</span></div><button class="btn primary" data-team-decide="go">Looks good, go on</button></div>` : ""}
      ${run.error ? `<p class="tr-error">${esc(run.error)}</p>` : ""}
      ${run.branch && !runActive() ? `<div class="wt">${BRANCH_ICON}<span>${run.changes ? `${run.changes} changed file${run.changes === 1 ? "" : "s"} on` : "Nothing changed on"} <code>${esc(run.branch)}</code></span><span class="spacer"></span><button class="btn small ghost" data-team-git>Review in Git</button></div>` : ""}
      ${resultsHTML(run)}
      ${talkHTML(run)}
    </article>`;
}

/* the conversation: the newest answer is open, older ones are folded */
function chatHTML(run) {
  const latest = run.chat.map((m) => m.who).lastIndexOf("boss");
  return run.chat.length ? `<div class="tr-chat">${run.chat.map((m, i) => m.who === "user"
    ? `<div class="tr-said"><p>${esc(m.text)}</p>${m.pictures ? `<small>${m.pictures} picture${m.pictures === 1 ? "" : "s"}</small>` : ""}${m.read ? "" : `<small>The boss reads this at the next check</small>`}</div>`
    : i === latest || m.text.length < 280 ? `<div class="md output tr-answer">${md(m.text)}</div>`
    : `<details class="tr-older"><summary>${esc(m.text.replace(/[#*_`>]/g, "").trim().split("\n")[0].slice(0, 110))}</summary><div class="md output tr-answer">${md(m.text)}</div></details>`).join("")}</div>` : "";
}

function talkHTML(run) {
  if (run.phase === "approval" && runActive()) return "";  // the plan has its own box
  const busy = run.state === "saving";
  return `<form class="tr-talk" id="talkForm">
    <div class="tr-talk-pics" id="talkPics">${talkPicsHTML()}</div>
    <textarea id="talkInput" rows="1" maxlength="6000" aria-label="Message to the boss" placeholder="${run.phase === "review" && runActive() ? "What should change? A picture helps…" : runActive() ? "Tell the boss something while the team works…" : "Ask the boss, or say what to change…"}"></textarea>
    <button type="button" class="icon-btn" data-talk-attach title="Add a picture" aria-label="Add a picture"><svg viewBox="0 0 24 24"><path d="m21 11-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l9-9a3.7 3.7 0 0 1 5.2 5.2l-9 9a1.8 1.8 0 0 1-2.6-2.6L15.5 6"/></svg></button>
    <button class="btn primary" ${busy ? "disabled" : ""}>Send</button></form>`;
}

const talkPicsHTML = () => S.talkPics.map((p) => `<span class="tr-talk-pic"><img src="${p.url}" alt="${esc(p.name)}"><button type="button" data-talk-drop="${p.key}" aria-label="Remove ${esc(p.name)}">${ICON.x}</button></span>`).join("");

async function addTalkPictures(files) {
  for (const file of [...files]) {
    if (!file.type.startsWith("image/")) { toast(`${file.name || "That file"} is not an image`, "error"); continue; }
    const pic = { key: Math.random().toString(36).slice(2), name: file.name || "picture.png", url: URL.createObjectURL(file), id: null };
    S.talkPics.push(pic);
    $("#talkPics").innerHTML = talkPicsHTML();
    try { pic.id = (await api("/api/photos", { body: file, headers: { "X-Filename": encodeURIComponent(pic.name), "Content-Type": "application/octet-stream" } })).id; }
    catch (e) { toast(e.message, "error"); S.talkPics = S.talkPics.filter((x) => x !== pic); if ($("#talkPics")) $("#talkPics").innerHTML = talkPicsHTML(); }
  }
}

async function sendTalk() {
  const input = $("#talkInput"), text = input.value.trim();
  if (!text && !S.talkPics.length) { input.focus(); return; }
  if (S.talkPics.some((p) => !p.id)) { toast("The picture is still uploading — one moment"); return; }
  const button = $("#talkForm .btn");
  button.disabled = true;
  try {
    const snap = await api("/api/team/say", { body: { run: S.run.id, text, photos: S.talkPics.map((p) => p.id) } });
    S.talkPics = [];
    const now = $("#talkInput");  // the live update may have redrawn the box while the message was on its way
    if (now?.value.trim() === text) now.value = "";
    if ($("#talkPics")) $("#talkPics").innerHTML = "";
    S.run = snap;
    renderRun();
  } catch (e) { toast(e.message, "error"); button.disabled = false; }
}

async function talkAgain(file) {
  try {
    S.run = await api("/api/team/open", { body: { file } });
    applyMissionMode("boss");
    setView("mission");
    renderRun();
    $("#talkInput")?.focus();
  } catch (e) { toast(e.message, "error"); }
}

function jobCardHTML(j) {
  const w = workerInfo(j.worker);
  const live = j.status === "Running";
  const model = j.model ? w.models?.find((m) => m.id === j.model)?.label || j.model : "";
  const title = (id) => S.run.jobs.find((x) => x.id === id)?.title || id;
  const planned = (S.run.phase === "approval" || S.run.phase === "planning") && !j.started && !j.ended;
  const waits = { Queued: "Waiting", Waiting: "Helpers at work", Checking: "Boss is checking" };
  const opened = j.activity.join("\n");  // a running worker's choice shows as soon as it opens the skill
  const chips = planned ? j.suggested : [...new Set([...j.skills, ...j.offered.filter((s) => new RegExp(`\\.mc-skills[\\\\/]+${s.replace(/[^\w.-]+/g, "-").replace(/\./g, "\\.")}[\\\\/]`, "i").test(opened))])];
  const pics = j.files.filter((f) => IMG_FILE.test(f)), other = j.files.filter((f) => !IMG_FILE.test(f));
  const last = j.activity[j.activity.length - 1];
  return `
    <article class="tr-job ${live ? "is-running" : ""} ${j.parent ? "is-helper" : ""}" data-job="${esc(j.id)}" style="--agent:${w.color}">
      <header><span class="avatar sm">${esc(w.name[0])}</span>
        <div class="lane-title"><b>${esc(j.title)}</b><small>${esc(w.name)}${model ? ` · ${esc(model)}` : ""}${j.parent ? ` · helps “${esc(title(j.parent))}”` : ""}</small></div>
        <span class="timer" data-job-timer="${esc(j.id)}">${jobTime(j)}</span>
        ${planned ? "" : `<span class="status ${statusClass(j.status)}"><i></i>${esc(waits[j.status] || j.status)}</span>`}</header>
      ${j.connectors.length || chips.length || j.web || j.depends_on.length ? `<div class="tr-tags">
        ${j.connectors.map((c) => `<span class="chip ${j.access?.[c] === "look" ? "plain" : "mc"}" title="${j.access?.[c] === "look" ? "May only look in this app" : "May change things in this app"}">${esc(c)} · ${j.access?.[c] === "look" ? "looks" : "edits"}</span>`).join("")}${j.web ? `<span class="chip plain">Web</span>` : ""}
        ${chips.map((s) => `<span class="chip plain" title="${planned ? "Skill the boss suggests; the worker decides" : "Skill this worker chose"}">${esc(s)}</span>`).join("")}
        ${j.depends_on.length ? `<small class="muted">after ${esc(j.depends_on.map(title).join(", "))}</small>` : ""}</div>` : ""}
      ${planned ? `<div class="tr-brief">${md(j.brief)}</div>` : `<details class="tr-more"><summary>What the boss asked for</summary><div class="tr-brief">${md(j.brief)}</div></details>`}
      ${pics.length && S.run.folder ? `<div class="tr-pics">${pics.map((f) => `<button data-view-file="${esc(f)}" title="${esc(f)}"><img src="${esc(fileUrl(f))}" alt="${esc(f.split("/").pop())}" loading="lazy"></button>`).join("")}</div>` : ""}
      ${other.length ? `<ul class="tr-files">${other.slice(0, 8).map((f) => `<li><button class="link" data-view-file="${esc(f)}">${esc(f)}</button></li>`).join("")}${other.length > 8 ? `<li class="muted">and ${other.length - 8} more</li>` : ""}</ul>` : ""}
      ${(j.checks || []).map((c) => `<p class="tr-check ${c.ok ? "ok" : "bad"}"><b>${c.ok ? "The boss checked the app: good" : c.ok === false ? "The boss checked the app: not good" : "The boss could not check the app"}</b> ${esc(c.text)}</p>`).join("")}
      ${browserRowHTML(j)}
      ${j.output || live ? `<div class="tr-out md output" data-job-out>${j.output ? md(j.output) : `<span class="muted">Working…</span>`}</div>` : ""}
      ${j.activity.length ? `<details class="activity" data-activity="job-${esc(j.id)}"><summary>${ICON.pulse}<span>${j.activity.length} events · ${esc(last)}</span></summary><pre>${esc(j.activity.join("\n"))}</pre></details>` : ""}
    </article>`;
}

function renderTeam() {
  const run = S.run, box = $("#teamRun");
  if (run?.kind !== "team" && S.agents.length && !S.agents.some((a) => a.found)) {
    box.innerHTML = `<div class="tr-empty"><p><b>No agents on this PC yet.</b> Install at least one of Claude Code, Codex, Antigravity or GitHub Copilot, then press Rescan in the sidebar and sign in under Profile, Connections. <a href="https://github.com/MaSsTerKidd0/MultiAgentMissionControl/blob/main/GUIDE.md" target="_blank" rel="noreferrer">The guide shows how</a>.</p></div>`;
    return;
  }
  if (run?.kind !== "team") {
    box.innerHTML = `<div class="tr-empty"><p><b>Example:</b> “Make a crate shop for my Roblox game.” The boss could send the research to Gemini, the crate textures to Nano Banana and the 3D models to Astra, then put it all together itself.</p></div>`;
    return;
  }
  const open = new Set($$("#teamRun .activity[open]").map((d) => d.dataset.activity));
  const draft = $("#planChange")?.value || "";
  const said = $("#talkInput"), talk = said && { text: said.value, focus: document.activeElement === said, at: said.selectionStart };
  const older = $$("#teamRun .tr-older").map((d) => d.open);
  const rounds = [...new Set(run.jobs.map((j) => j.round))].reverse();  // newest work on top
  box.innerHTML = bossCardHTML(run) + rounds.map((r) => `
    ${rounds.length > 1 ? `<div class="section-title">Round ${r}</div>` : ""}
    <div class="tr-jobs">${run.jobs.filter((j) => j.round === r).map(jobCardHTML).join("")}</div>`).join("");
  open.forEach((id) => { const d = $(`#teamRun .activity[data-activity="${CSS.escape(id)}"]`); if (d) d.open = true; });
  if (draft && $("#planChange")) $("#planChange").value = draft;
  $$("#teamRun .tr-older").forEach((d, i) => { d.open = !!older[i]; });
  if (talk && $("#talkInput")) {  // the screen refreshes while you write
    $("#talkInput").value = talk.text;
    if (talk.focus) { $("#talkInput").focus(); $("#talkInput").setSelectionRange(talk.at, talk.at); }
    growTalk();
  }
  if (S.viewer.run !== run.id && S.viewer.tabs.length) { S.viewer.tabs = []; renderViewer(); }
  $$("#teamRun [data-job-out]").forEach((el) => { if (el.closest(".is-running")) el.scrollTop = el.scrollHeight; });
}

function growTalk() {
  const t = $("#talkInput");
  t.style.height = "auto";
  t.style.height = `${Math.min(t.scrollHeight + 2, 200)}px`;
}

function renderTeamRunbar() {
  const run = S.run, jobs = run.jobs, ended = jobs.filter((j) => j.ended).length;
  $("#runTitle").textContent = runActive() ? (run.phase === "working" ? `${PHASES.working} · ${ended} of ${jobs.length} job${jobs.length === 1 ? "" : "s"} done` : PHASES[run.phase])
    : { done: "Mission complete", partial: "Finished with issues", stopped: "Stopped" }[run.state] || run.state;
  $("#runDot").className = "dot " + (["approval", "review"].includes(run.phase) && runActive() ? "warn" : runActive() ? "live" : run.state === "done" ? "ok" : "warn");
  $("#runProgress").style.width = `${!runActive() ? 100 : jobs.length ? (ended / jobs.length) * 100 : 0}%`;
  if (!runActive()) $("#runMeta").textContent = run.report ? `Saved to Missions/${run.report}` : "";
  const usages = [run.boss.usage, ...jobs.map((j) => j.usage)].filter(Boolean), costs = usages.filter((u) => u.cost != null);
  $("#runUsage").innerHTML = usages.length ? `Σ <b>${fmtTok(usages.reduce((s, u) => s + u.total, 0))}</b> tokens${costs.length ? ` · <b>${fmtCost(costs.reduce((s, u) => s + u.cost, 0))}</b>` : ""}` : "";
  $("#compareBtn").hidden = true;
  $("#stopBtn").hidden = !runActive();
  $("#viewReportBtn").hidden = $("#obsidianReportBtn").hidden = !run.report;
  $("#teamFolderBtn").hidden = !(run.folder && !run.repo);
}

const jobTimers = new Map();
function onTeamEvent(ev) {
  if (!ev.job) { // the boss itself
    const boss = S.run.boss;
    if (ev.kind === "activity") { boss.activity.push(ev.text); const el = $("[data-boss-activity]"); if (el) el.textContent = ev.text; }
    else if (ev.kind === "usage") { boss.usage = ev.usage; const el = $("[data-boss-usage]"); if (el) el.innerHTML = usageHTML(ev.usage); renderTeamRunbar(); }
    return;
  }
  const job = S.run.jobs.find((j) => j.id === ev.job);
  if (!job) return refreshSoon();
  if (ev.kind === "status") { Object.assign(job, ev.data); renderTeam(); renderTeamRunbar(); renderAgentStatus(); return; }
  if (ev.kind === "usage") { job.usage = ev.usage; renderTeamRunbar(); return; }
  if (ev.kind === "delta") job.output += ev.text; else if (ev.kind === "activity") job.activity.push(ev.text);
  if (jobTimers.has(job.id)) return;
  jobTimers.set(job.id, setTimeout(() => {
    jobTimers.delete(job.id);
    const old = $(`#teamRun [data-job="${CSS.escape(job.id)}"]`);
    if (!old) return;
    const opened = [...old.querySelectorAll("details")].map((d) => d.open);
    const out = old.querySelector("[data-job-out]");
    const stick = !out || out.scrollHeight - out.scrollTop - out.clientHeight < 40, top = out?.scrollTop || 0;
    const tmp = document.createElement("div");
    tmp.innerHTML = jobCardHTML(job).trim();
    const fresh = tmp.firstElementChild;
    old.replaceWith(fresh);
    [...fresh.querySelectorAll("details")].forEach((d, i) => { d.open = !!opened[i]; });
    const next = fresh.querySelector("[data-job-out]");
    if (next) next.scrollTop = stick ? next.scrollHeight : top;
  }, 150));
}

(function wireTeam() {
  $("#missionMode").addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (b) applyMissionMode(b.dataset.mode); });
  $("#bossSelect").addEventListener("change", (e) => {
    const [agent, ...model] = e.target.value.split("|");
    S.team.boss = { agent, model: model.join("|"), effort: "" };
    saveTeam();
  });
  $("#teamPill").addEventListener("click", async () => { if (!S.teamInfo) await loadTeamInfo(); teamModal(); });
  $("#modal").addEventListener("input", (e) => { if (e.target.closest("#teamModal")) onTeamInput(e); });
  $("#modal").addEventListener("click", (e) => {
    if (e.target.closest("[data-tm-skills]")) { closeModal(); return setView("skills"); }
  });
  const pick = Object.assign(document.createElement("input"), { type: "file", accept: "image/*", multiple: true });
  pick.addEventListener("change", () => { addTalkPictures(pick.files); pick.value = ""; });
  $("#teamRun").addEventListener("submit", (e) => { e.preventDefault(); sendTalk(); });
  $("#teamRun").addEventListener("input", (e) => { if (e.target.id === "talkInput") growTalk(); });
  $("#teamRun").addEventListener("keydown", (e) => {
    if (e.target.id === "talkInput" && e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); e.stopPropagation(); sendTalk(); }
  });
  $("#historyReader").addEventListener("click", (e) => { const b = e.target.closest("[data-talk-mission]"); if (b) talkAgain(b.dataset.talkMission); });
  $("#teamRun").addEventListener("click", async (e) => {
    if (e.target.closest("[data-talk-attach]")) return pick.click();
    const drop = e.target.closest("[data-talk-drop]");
    if (drop) { S.talkPics = S.talkPics.filter((p) => p.key !== drop.dataset.talkDrop); $("#talkPics").innerHTML = talkPicsHTML(); return; }
    const decide = e.target.closest("[data-team-decide]");
    if (decide) {
      const text = $("#planChange")?.value.trim() || "";
      if (decide.dataset.teamDecide === "change" && !text) { toast("Write what should change first", "error"); $("#planChange").focus(); return; }
      decide.disabled = true;
      try { await api("/api/team/decide", { body: { run: S.run.id, action: decide.dataset.teamDecide, text } }); if ($("#planChange")) $("#planChange").value = ""; }
      catch (err) { toast(err.message, "error"); decide.disabled = false; }
      return;
    }
    if (e.target.closest("[data-team-git]")) { S.git.tab = "branches"; setView("git"); selectRepo(S.run.repo); }
  });
  $("#teamFolderBtn").addEventListener("click", () =>
    api("/api/open", { body: { target: "mission-files", path: S.run.folder } }).catch((e) => toast(e.message, "error")));
  setInterval(() => $$("#teamRun [data-job-timer]").forEach((el) => {
    const j = S.run?.jobs?.find((x) => x.id === el.dataset.jobTimer);
    if (j) el.textContent = jobTime(j);
  }), 1000);
  applyMissionMode(S.missionMode);
  loadTeamInfo();
})();

async function loadTeamInfo() {
  try { S.teamInfo = await api("/api/team"); renderBossSelect(); renderTeam(); } catch (e) { toast(e.message, "error"); }
}
