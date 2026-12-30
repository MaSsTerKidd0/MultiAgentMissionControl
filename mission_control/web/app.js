"use strict";
/* Mission Control UI — vanilla JS, no build step. */

const TOKEN = document.querySelector('meta[name="token"]').content;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const unesc = (s) => String(s).replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
const slug = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "-");
const store = {
  get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set: (k, v) => localStorage.setItem(k, JSON.stringify(v)),
};

const ICON = {
  x: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  copy: '<svg viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></svg>',
  ext: '<svg viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="m5 12 4 4 10-10"/></svg>',
  pulse: '<svg viewBox="0 0 24 24"><path d="M3 12h4l3-8 4 16 3-8h4"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
  lock: '<svg viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M7 4v16l13-8z"/></svg>',
};

const S = {
  agents: [],
  selected: new Set(store.get("selected", ["codex", "claude", "antigravity"])),
  angles: store.get("angles", {}),
  models: store.get("models", {}),
  connSel: new Set(store.get("connSel", [])),
  photos: [],
  run: null,
  tasks: [],
  columns: ["ready", "in-progress", "review", "blocked", "done"],
  handoffs: [],
  connectors: [],
  presets: [],
  health: {},
  missions: [],
  activeMission: null,
  memorySaved: "",
};

/* ---------------- api ---------------- */
async function api(path, opts = {}) {
  const headers = { "X-Token": TOKEN, ...(opts.headers || {}) };
  let body = opts.body;
  if (body !== undefined && !(body instanceof Blob) && typeof body !== "string") {
    body = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, { method: opts.method || (body !== undefined ? "POST" : "GET"), headers, body });
  const data = await res.json().catch(() => ({}));
  if (res.status === 404 && data.error === "Not found" && path.startsWith("/api/"))
    // The page is newer than the server process still running: only a restart loads the new server code.
    throw new Error("Mission Control was updated. Close this window and open Mission Control again.");
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function toast(text, level = "") {
  const el = document.createElement("div");
  el.className = `toast ${level}`;
  el.innerHTML = `${level === "error" ? "⚠️" : level === "ok" ? "✅" : "ℹ️"}<span>${esc(text)}</span>`;
  $("#toasts").append(el);
  setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .3s"; }, 4200);
  setTimeout(() => el.remove(), 4600);
}

async function copyText(text, label = "Copied") {
  try { await navigator.clipboard.writeText(text); toast(label, "ok"); }
  catch { toast("Clipboard is not available", "error"); }
}

/* ---------------- markdown ---------------- */
const vaultImg = (p) => `/vault-file?path=${encodeURIComponent(unesc(p).trim())}&t=${encodeURIComponent(TOKEN)}`;

function inline(text) {
  const codes = [];
  let s = String(text).replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = esc(s);
  s = s.replace(/!\[\[([^\]|]+?)(?:\|[^\]]*)?\]\]/g, (_, p) => `<img src="${vaultImg(p)}" alt="${p}">`);
  s = s.replace(/\[\[([^\]|]+?)(?:\|([^\]]*))?\]\]/g, (_, p, a) => `<span class="wikilink">${a || p.split("/").pop()}</span>`);
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, src) => `<img alt="${alt}" src="${/^https?:/i.test(src) ? src : vaultImg(src)}">`);
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, t, href) =>
    /^(https?:|obsidian:|mailto:)/i.test(href) ? `<a href="${href}" target="_blank" rel="noopener">${t}</a>` : `<span class="wikilink">${t}</span>`);
  s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (_, pre, url) => `${pre}<a href="${url}" target="_blank" rel="noopener">${url}</a>`);
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/__([^_]+)__/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<em>$2</em>");
  s = s.replace(/~~([^~]+)~~/g, "<del>$1</del>");
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${esc(codes[i])}</code>`);
}

const RE = {
  fence: /^\s*(```|~~~)/, heading: /^(#{1,6})\s+(.*)$/, hr: /^\s*([-*_])(\s*\1){2,}\s*$/,
  quote: /^\s*>/, list: /^(\s*)([-*+]|\d+[.)])\s+(.*)$/, tableRow: /^\s*\|.*\|\s*$/, tableSep: /^\s*\|?\s*:?-{2,}/,
};
const isBlock = (l) => RE.fence.test(l) || RE.heading.test(l) || RE.hr.test(l) || RE.quote.test(l) || RE.list.test(l) || RE.tableRow.test(l);

function renderList(items) {
  let html = "";
  const stack = [];
  for (const it of items) {
    while (stack.length && it.indent < stack[stack.length - 1].indent) html += `</li></${stack.pop().tag}>`;
    const top = stack[stack.length - 1];
    if (!top || it.indent > top.indent) {
      const tag = it.ordered ? "ol" : "ul";
      stack.push({ indent: it.indent, tag });
      html += `<${tag}>`;
    } else html += "</li>";
    let text = it.text, cls = "";
    const task = text.match(/^\[([ xX])\]\s+(.*)$/);
    if (task) { cls = ' class="task"'; text = (task[1] === " " ? "☐ " : "☑ ") + task[2]; }
    html += `<li${cls}>${inline(text)}`;
  }
  while (stack.length) html += `</li></${stack.pop().tag}>`;
  return html;
}

function md(src) {
  const lines = String(src || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let i = 0;
  if (lines[0]?.trim() === "---") {
    const end = lines.findIndex((l, j) => j > 0 && l.trim() === "---");
    if (end > 0) i = end + 1;
  }
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (RE.fence.test(line)) {
      const buf = [];
      i++;
      while (i < lines.length && !RE.fence.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre><code>${esc(buf.join("\n"))}</code></pre>`);
    } else if (!line.trim()) {
      i++;
    } else if ((m = line.match(RE.heading))) {
      const level = Math.min(m[1].length, 4);
      out.push(`<h${level}>${inline(m[2])}</h${level}>`);
      i++;
    } else if (RE.hr.test(line)) {
      out.push("<hr>");
      i++;
    } else if (RE.quote.test(line)) {
      const buf = [];
      while (i < lines.length && RE.quote.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${md(buf.join("\n"))}</blockquote>`);
    } else if (RE.tableRow.test(line) && RE.tableSep.test(lines[i + 1] || "")) {
      const cells = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && RE.tableRow.test(lines[i])) rows.push(cells(lines[i++]));
      out.push(`<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows
        .map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
    } else if (RE.list.test(line)) {
      const items = [];
      while (i < lines.length) {
        const lm = lines[i].match(RE.list);
        if (lm) { items.push({ indent: lm[1].replace(/\t/g, "  ").length, ordered: /\d/.test(lm[2]), text: lm[3] }); i++; continue; }
        if (lines[i].trim() && /^\s{2,}/.test(lines[i]) && items.length) { items[items.length - 1].text += " " + lines[i].trim(); i++; continue; }
        break;
      }
      out.push(renderList(items));
    } else {
      const buf = [];
      while (i < lines.length && lines[i].trim() && !isBlock(lines[i])) buf.push(lines[i++]);
      if (!buf.length) buf.push(lines[i++]);
      out.push(`<p>${buf.map(inline).join("<br>")}</p>`);
    }
  }
  return out.join("\n");
}

/* ---------------- helpers ---------------- */
const agentById = (id) => S.agents.find((a) => a.id === id);
const agentByOwner = (owner) => {
  const o = String(owner || "").toLowerCase();
  return S.agents.find((a) => o === a.id || o === a.command || o === a.name.toLowerCase() || (a.id === "antigravity" && o === "agy") || (a.id === "copilot" && /^(github[ -])?copilot$/.test(o)));
};
const statusClass = (s) => "s-" + slug(s);
const angleOf = (id) => (S.angles[id] || (S.repoSel ? agentById(id)?.buildAngle : "") || agentById(id)?.angle || "").trim();
const isLive = (s) => s === "Running" || s === "Queued" || s === "Checking";
const fmtSecs = (s) => (s < 60 ? `${Math.floor(s)}s` : `${Math.floor(s / 60)}m ${String(Math.floor(s % 60)).padStart(2, "0")}s`);
const fmtDate = (t) => new Date(t * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const runActive = () => S.run && (S.run.state === "running" || S.run.state === "saving");
const fmtTok = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(2)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n || 0));
const fmtCost = (c) => (c == null ? "" : c < 0.01 ? `≈$${c.toFixed(4)}` : `≈$${c.toFixed(2)}`);

/* ---- models ---- */
const modelOf = (id) => S.models[id]?.model || "";
const effortOf = (id) => S.models[id]?.effort || "";
const laneOptions = (id) => ({ angle: angleOf(id), model: modelOf(id), effort: effortOf(id) });

function modelSelect(a, lane) {
  const current = lane ? lane.model || "" : modelOf(a.id);
  const models = a.models || [];
  const defLabel = a.defaultModel ? `Default · ${models.find((m) => m.id === a.defaultModel)?.label || a.defaultModel}` : "Default model";
  let opts = `<option value="">${esc(defLabel)}</option>` +
    models.map((m) => `<option value="${esc(m.id)}" ${m.id === current ? "selected" : ""}>${esc(m.label)}</option>`).join("");
  if (current && !models.some((m) => m.id === current)) opts += `<option value="${esc(current)}" selected>${esc(current)}</option>`;
  let html = `<select data-model="${a.id}" title="Model for ${esc(a.name)}" ${lane && isLive(lane.status) ? "disabled" : ""}>${opts}</select>`;
  const active = models.find((m) => m.id === (current || a.defaultModel));
  if (active?.efforts?.length) {
    const eff = lane ? lane.effort || "" : effortOf(a.id);
    html += `<select class="effort" data-effort="${a.id}" title="Reasoning effort" ${lane && isLive(lane.status) ? "disabled" : ""}>
      <option value="">${esc(a.defaultEffort ? `Effort · ${a.defaultEffort}` : "Default effort")}</option>
      ${active.efforts.map((e) => `<option value="${esc(e)}" ${e === eff ? "selected" : ""}>${esc(e)}</option>`).join("")}</select>`;
  }
  return `<div class="lane-config">${html}</div>`;
}

function usageHTML(u) {
  if (!u) return "";
  const tip = [`Input ${u.input.toLocaleString()} tokens`, u.cached ? `of which cached ${u.cached.toLocaleString()}` : "",
    `Output ${u.output.toLocaleString()}`, u.reasoning ? `Reasoning ${u.reasoning.toLocaleString()}` : "",
    u.model ? `Model ${u.model}` : "", u.cost != null ? `${fmtCost(u.cost)} at API prices. An estimate: with a subscription this comes out of your plan, not a bill` : "Cost not reported by this CLI"].filter(Boolean).join("\n");
  return `<span class="usage" title="${esc(tip)}">↑<b>${fmtTok(u.input)}</b> ↓<b>${fmtTok(u.output)}</b>${u.cost != null ? ` <span class="cost">${fmtCost(u.cost)}</span>` : ""}</span>`;
}

/* ---- connector picker ---- */
function validConnSel() {
  const ids = new Set(S.connectors.map((c) => c.id));
  return [...S.connSel].filter((id) => ids.has(id));
}

function renderConnPill() {
  const sel = validConnSel();
  const names = S.connectors.filter((c) => sel.includes(c.id)).map((c) => c.name);
  $("#connPill").classList.toggle("active", sel.length > 0);
  $("#connPillText").textContent = sel.length ? (sel.length <= 2 ? names.join(", ") : `${sel.length} connectors`) : "No connectors";
}

function renderConnPopover() {
  const groups = { workspace: "This workspace", claude: "From Claude Code", codex: "From Codex", antigravity: "From Antigravity", copilot: "From GitHub Copilot" };
  const sel = new Set(validConnSel());
  const body = Object.entries(groups).map(([key, label]) => {
    const list = S.connectors.filter((c) => c.source === key && c.enabled);
    if (!list.length) return "";
    return `<h4>${label}</h4>` + list.map((c) => {
      const h = S.health[c.id];
      const dot = h?.ok ? "ok" : h?.auth ? "warn" : h && h.state !== "testing" ? "bad" : "";
      return `<label class="pick"><input type="checkbox" data-pick="${esc(c.id)}" ${sel.has(c.id) ? "checked" : ""}>
        <span class="dot ${dot}"></span>${esc(c.name)}<small>${c.transport === "http" ? "remote" : "local"}</small></label>`;
    }).join("");
  }).join("");
  $("#connPopover").innerHTML = (body || `<div class="note">No connectors configured yet. Add one on the Connectors page.</div>`) +
    `<div class="actions"><button class="btn small ghost" data-pick-none>Use none</button><span class="spacer"></span><button class="btn small ghost" data-goto-conn>Manage…</button></div>
     <div class="note">Every agent in the mission gets exactly these servers. They may call their tools; built-in file edits and shell commands stay off. With none selected, agents run with no tools at all.</div>`;
}

function ownerChip(owner) {
  const a = agentByOwner(owner);
  if (!owner || owner === "unassigned") return `<span class="chip plain">Unassigned</span>`;
  return a
    ? `<span class="chip" style="--agent:${a.color}"><span class="mini">${esc(a.name[0])}</span>${esc(a.name)}</span>`
    : `<span class="chip"><span class="mini">${esc(owner[0].toUpperCase())}</span>${esc(owner)}</span>`;
}

/* ---------------- navigation ---------------- */
function setView(name) {
  $$("#nav button, #moreMenu [data-view], #profileBtn").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  $("#moreBtn").classList.toggle("active", !!$(`#moreMenu [data-view="${name}"]`));  // the open screen is in More
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  store.set("view", name);
  if (name === "board") loadTasks();
  if (name === "connectors" && !S.connectors.length) loadConnectors();
  if (name === "history") loadMissions();
  if (name === "memory") loadMemory();
  if (name === "git") loadRepos();
  if (name === "images") loadImages();
  if (name === "usage") loadUsage();
  if (name === "skills" && typeof loadSkills === "function") loadSkills();
  if (name === "projects" && typeof loadProjects === "function") loadProjects();
  if (name === "profile" && typeof loadProfile === "function") loadProfile();
}

/* ---------------- sidebar agents ---------------- */
function renderAgentStatus() {
  $("#agentStatus").innerHTML = S.agents.map((a) => {
    const lane = S.run?.lanes?.[a.id] || (S.run?.kind === "team" && runActive() ? teamBusy(a.id) : null);
    const live = lane && isLive(lane.status);
    const dot = live ? "live" : a.found ? "ok" : "bad";
    const sub = live ? `${lane.status}…` : a.found ? a.version || "CLI ready" : `Install ${a.command}`;
    return `<div class="agent-row" style="--agent:${a.color}" title="${esc(a.path || "Not found on this PC")}">
      <span class="avatar">${esc(a.name[0])}</span>
      <div><b>${esc(a.name)}</b><small>${esc(sub)}</small>${typeof quotaMini === "function" ? quotaMini(a.id) : ""}</div>
      <span class="dot ${dot}"></span></div>`;
  }).join("") || `<div class="agent-row"><span class="spinner"></span><small class="muted">Detecting CLIs…</small></div>`;
}

function renderToggles() {
  $("#agentToggles").innerHTML = S.agents.map((a) => `
    <button class="agent-toggle ${S.selected.has(a.id) ? "on" : ""} ${a.found ? "" : "missing"}" data-agent="${a.id}"
      style="--agent:${a.color}" title="${a.found ? "Toggle " + esc(a.name) : esc(a.name) + " CLI not found"}">
      <span class="mini">${esc(a.name[0])}</span>${esc(a.name)}</button>`).join("");
}

/* ---------------- composer & photos ---------------- */
function renderPhotos() {
  $("#attachments").innerHTML = S.photos.map((p) => `
    <div class="thumb ${p.loading ? "loading" : ""}" data-key="${p.key}" title="${esc(p.name)}">
      <img src="${p.url}" alt="">
      <span class="name">${esc(p.name)}</span>
      <button class="x" data-remove="${p.key}" title="Remove">${ICON.x}</button>
    </div>`).join("");
}

async function addFiles(fileList) {
  if (document.activeElement?.id === "talkInput") return addTalkPictures(fileList);  // pasted into the message to the boss
  const files = [...fileList];
  for (const file of files) {
    if (!file.type.startsWith("image/")) { toast(`${file.name || "That file"} is not an image`, "error"); continue; }
    const name = file.name && file.name !== "image.png" ? file.name : `pasted-${new Date().toISOString().slice(11, 19).replace(/:/g, "")}.png`;
    const photo = { key: Math.random().toString(36).slice(2), name, url: URL.createObjectURL(file), id: null, loading: true };
    S.photos.push(photo);
    renderPhotos();
    try {
      const res = await api("/api/photos", { body: file, headers: { "X-Filename": encodeURIComponent(name), "Content-Type": "application/octet-stream" } });
      photo.id = res.id;
      photo.loading = false;
    } catch (e) {
      toast(e.message, "error");
      S.photos = S.photos.filter((p) => p !== photo);
    }
    renderPhotos();
  }
}

function removePhoto(key) {
  const photo = S.photos.find((p) => p.key === key);
  if (!photo) return;
  S.photos = S.photos.filter((p) => p !== photo);
  if (photo.id) api(`/api/photos/${photo.id}`, { method: "DELETE" }).catch(() => {});
  URL.revokeObjectURL(photo.url);
  renderPhotos();
}

function autosize() {
  const t = $("#missionInput");
  t.style.height = "auto";
  t.style.height = Math.min(t.scrollHeight, 320) + "px";
}

function updateHandoffs(list) {
  if (list) S.handoffs = list;
  const sel = $("#handoffSelect");
  const current = sel.value;
  const titles = Object.fromEntries(S.tasks.map((t) => [t.file, t.title]));
  sel.innerHTML = `<option value="">No handoff note</option>` +
    S.handoffs.map((f) => `<option value="${esc(f)}">${esc(titles[f] || f.replace(/\.md$/, ""))}</option>`).join("");
  sel.value = S.handoffs.includes(current) ? current : "";
}

/* ---------------- runs ---------------- */
async function startRun() {
  if (S.missionMode === "boss") return startTeamRun();
  const mission = $("#missionInput").value.trim();
  const agents = {};
  for (const a of S.agents) if (S.selected.has(a.id)) agents[a.id] = laneOptions(a.id);
  if (!mission) { toast("Write a mission first", "error"); $("#missionInput").focus(); return; }
  if (!Object.keys(agents).length) { toast("Turn on at least one agent", "error"); return; }
  if (S.photos.some((p) => p.loading)) { toast("Photos are still uploading — one moment"); return; }
  if (runActive()) { toast("A mission is already running", "error"); return; }
  $("#runBtn").disabled = true;
  try {
    const snap = await api("/api/run", { body: { mission, agents, handoff: $("#handoffSelect").value || null,
      photos: S.photos.map((p) => p.id), connectors: validConnSel(), ...runExtras() } });
    if (S.run?.id !== snap.id) S.run = snap;
    renderRun();
  } catch (e) {
    toast(e.message, "error");
  } finally {
    $("#runBtn").disabled = runActive();
  }
}

async function prepare() {
  const mission = $("#missionInput").value.trim();
  const agents = {};
  for (const a of S.agents) if (S.selected.has(a.id)) agents[a.id] = laneOptions(a.id);
  try {
    const res = await api("/api/prepare", { body: { mission, agents, handoff: $("#handoffSelect").value || null, photos: S.photos.map((p) => p.id) } });
    openModal(`
      <div class="modal wide">
        <h2>Prompts ready to paste</h2>
        <p>Paste each into its desktop app with this vault open as the project${S.photos.length ? ", and attach the same photos" : ""}. Also saved to <code>Missions/${esc(res.report)}</code>.</p>
        ${Object.entries(res.prompts).map(([id, text]) => {
          const a = agentById(id);
          return `<div class="prompt-box" style="--agent:${a.color}"><header><span class="avatar" style="width:24px;height:24px;font-size:11px">${esc(a.name[0])}</span>${esc(a.name)}
            <span class="spacer"></span><button class="btn small ghost" data-copy="${esc(text)}">${ICON.copy}Copy</button></header><pre>${esc(text)}</pre></div>`;
        }).join("")}
        <footer><button class="btn" data-close>Done</button></footer>
      </div>`);
  } catch (e) { toast(e.message, "error"); }
}

function laneHTML(a) {
  const lane = S.run?.lanes?.[a.id];
  const on = S.selected.has(a.id);
  const status = lane ? lane.status : a.found ? "Idle" : "Not installed";
  const live = lane && isLive(lane.status);
  const angle = lane ? lane.angle : angleOf(a.id);
  const off = !lane && !on;
  let body;
  if (lane?.output) {
    body = `<div class="md output">${md(lane.output)}${live ? '<span class="caret"></span>' : ""}</div>`;
  } else {
    const msg = live ? (lane.status === "Queued" ? "Queued…" : "Thinking…") : off ? "Turned off — enable it in the composer" : a.found ? "Waiting for a mission" : `Install the <code>${esc(a.command)}</code> CLI and sign in`;
    body = `<div class="lane-empty"><div><div class="ring"></div>${msg}</div></div>`;
  }
  const acts = lane?.activity || [];
  const conns = lane ? S.run.connectors || [] : [];
  return `
    <article class="lane ${off ? "off" : ""} ${live ? "is-running" : ""}" id="lane-${a.id}" style="--agent:${a.color}">
      <header>
        <span class="avatar">${esc(a.name[0])}</span>
        <div class="lane-title"><b>${esc(a.name)}</b><small>${esc(a.version || a.command)}</small></div>
        ${conns.length ? `<span class="conn-chip" title="Connectors: ${esc(conns.join(", "))}">🔌 ${conns.length}</span>` : ""}
        <span class="timer" data-timer="${a.id}"></span>
        <span class="status ${statusClass(status)}"><i></i>${esc(status)}</span>
      </header>
      ${modelSelect(a, lane && isLive(lane.status) ? lane : null)}
      <input class="angle" data-angle="${a.id}" value="${esc(angle)}" placeholder="Assignment for ${esc(a.name)}" ${live ? "disabled" : ""}>
      <div class="lane-body">${body}</div>
      <footer>
        <details class="activity" data-activity="${a.id}">
          <summary>${ICON.pulse}<span>${acts.length ? `${acts.length} events · ${esc(acts[acts.length - 1])}` : "No activity yet"}</span></summary>
          <pre>${esc(acts.join("\n"))}</pre>
        </details>
        <span data-usage="${a.id}">${usageHTML(lane?.usage)}</span>
        <button class="btn small ghost" data-copy-lane="${a.id}" ${lane?.output ? "" : "disabled"}>${ICON.copy}Copy</button>
      </footer>
      ${lane?.worktree ? worktreeHTML(a, lane) : ""}
    </article>`;
}

function renderLanes() {
  const open = new Set($$(".activity[open]").map((d) => d.dataset.activity));
  $("#lanes").innerHTML = S.agents.map(laneHTML).join("");
  open.forEach((id) => { const d = $(`.activity[data-activity="${id}"]`); if (d) d.open = true; });
  tickTimers();
}

function renderLane(id) {
  const a = agentById(id);
  const old = $(`#lane-${id}`);
  if (!a || !old) return renderLanes();
  const body = old.querySelector(".lane-body");
  const stick = body.scrollHeight - body.scrollTop - body.clientHeight < 40;
  const wasOpen = old.querySelector(".activity")?.open;
  const tmp = document.createElement("div");
  tmp.innerHTML = laneHTML(a).trim();
  const fresh = tmp.firstElementChild;
  old.replaceWith(fresh);
  if (wasOpen) fresh.querySelector(".activity").open = true;
  const nb = fresh.querySelector(".lane-body");
  nb.scrollTop = stick ? nb.scrollHeight : body.scrollTop;
  tickTimers();
}

const pendingLanes = new Set();
function scheduleLane(id) {
  if (pendingLanes.has(id)) return;
  pendingLanes.add(id);
  setTimeout(() => {
    pendingLanes.delete(id);
    const lane = S.run?.lanes?.[id];
    const el = $(`#lane-${id}`);
    if (!lane || !el) return;
    const body = el.querySelector(".lane-body");
    const stick = body.scrollHeight - body.scrollTop - body.clientHeight < 40;
    body.innerHTML = `<div class="md output">${md(lane.output)}${isLive(lane.status) ? '<span class="caret"></span>' : ""}</div>`;
    if (stick) body.scrollTop = body.scrollHeight;
    el.querySelector("[data-copy-lane]").disabled = false;
  }, 60);
}

function updateActivity(id) {
  const lane = S.run?.lanes?.[id];
  const d = $(`.activity[data-activity="${id}"]`);
  if (!lane || !d) return;
  const acts = lane.activity;
  d.querySelector("summary span").textContent = `${acts.length} events · ${acts[acts.length - 1]}`;
  const pre = d.querySelector("pre");
  pre.textContent = acts.join("\n");
  pre.scrollTop = pre.scrollHeight;
}

function tickTimers() {
  const now = Date.now() / 1000;
  $$("[data-timer]").forEach((el) => {
    const lane = S.run?.lanes?.[el.dataset.timer];
    if (!lane?.started) { el.textContent = ""; return; }
    el.textContent = fmtSecs((lane.ended || now) - lane.started);
  });
  if (runActive()) $("#runMeta").textContent = `${fmtSecs(now - S.run.started)} elapsed`;
}

function renderRunbar() {
  const run = S.run;
  $("#runbar").hidden = !run;
  $("#runBadge").hidden = !runActive();
  $("#runBtn").disabled = runActive();
  if (!run) return;
  $("#teamFolderBtn").hidden = true;
  if (run.kind === "team") return renderTeamRunbar();
  const lanes = Object.values(run.lanes);
  const finished = lanes.filter((l) => l.ended).length;
  $("#runProgress").style.width = `${lanes.length ? (finished / lanes.length) * 100 : 0}%`;
  const titles = { running: `Running · ${finished} of ${lanes.length} finished`,
    saving: run.synthesis && isLive(run.synthesis.status) ? "Synthesizing the answers…" : "Saving report…", done: "Mission complete", partial: "Finished with issues", stopped: "Stopped" };
  $("#runTitle").textContent = titles[run.state] || run.state;
  $("#runDot").className = "dot " + (runActive() ? "live" : run.state === "done" ? "ok" : "warn");
  if (!runActive()) {
    const failures = lanes.filter((l) => l.status !== "Done").length;
    $("#runMeta").textContent = run.report ? `Saved to Missions/${run.report}${failures ? ` · ${failures} agent(s) need attention` : ""}` : "";
  }
  const usages = [...lanes.map((l) => l.usage), run.synthesis?.usage].filter(Boolean);
  const costs = usages.filter((u) => u.cost != null);
  $("#compareBtn").hidden = !(run.repo && !runActive() && lanes.some((l) => l.worktree));
  $("#runUsage").innerHTML = usages.length
    ? `Σ <b>${fmtTok(usages.reduce((s, u) => s + u.total, 0))}</b> tokens${costs.length ? ` · <b>${fmtCost(costs.reduce((s, u) => s + u.cost, 0))}</b>` : ""}`
      + (run.connectors?.length ? ` · 🔌 ${esc(run.connectors.join(", "))}` : "")
    : run.connectors?.length ? `🔌 ${esc(run.connectors.join(", "))}` : "";
  $("#stopBtn").hidden = !runActive();
  $("#viewReportBtn").hidden = $("#obsidianReportBtn").hidden = !run.report;
}

function renderRun() {
  renderRunbar();
  renderLanes();
  renderAgentStatus();
  renderSynthesis();
  if (typeof renderTeam === "function") renderTeam();
  if (typeof renderUpdateButton === "function") renderUpdateButton();
}

/* ---------------- live events ---------------- */
let refreshTimer = null;
function refreshSoon() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(loadState, 250);
}

function handleEvent(ev) {
  if (ev.type === "agents") {
    S.agents = ev.agents;
    renderAgentStatus(); renderToggles(); renderLanes();
    if (typeof renderBossSelect === "function") { renderBossSelect(); renderTeam(); }
  } else if (ev.type === "team") {
    if (!S.run || S.run.id !== ev.run) return refreshSoon();
    onTeamEvent(ev);
  } else if (ev.type === "run") {
    const was = runActive();
    S.run = ev.snapshot;
    renderRun();
    if (was && !runActive()) {
      const done = S.run.state === "done";
      toast(done ? "Mission complete — report saved to Obsidian" : `Mission ${S.run.state}. Report saved.`, done ? "ok" : "");
      document.title = done ? "✓ Mission Control" : "Mission Control";
      S.missions = [];
    }
  } else if (ev.type === "image") {
    onImageEvent(ev.job);
  } else if (ev.type === "browser") {
    if (S.run?.id === ev.run) onBrowserEvent(ev.view);
  } else if (ev.type === "quota") {
    if (typeof gotQuota === "function") gotQuota(ev.quota);
  } else if (ev.type === "update") {
    if (typeof applyUpdate === "function") applyUpdate(ev.update);
  } else if (ev.type === "skills") {
    if ($("#view-skills").classList.contains("active")) loadSkills();
  } else if (ev.type === "tasks") {
    loadTasks();
  } else if (ev.type === "projects") {
    if (typeof loadProjects === "function" && !S.pj?.dirty) loadProjects();
  } else if (ev.type === "lane" && ev.agent === "synthesis") {
    if (!S.run || S.run.id !== ev.run) return refreshSoon();
    onSynthesisEvent(ev);
  } else if (ev.type === "lane") {
    if (!S.run || S.run.id !== ev.run) return refreshSoon();
    const lane = S.run.lanes[ev.agent];
    if (!lane) return;
    if (ev.kind === "delta") { lane.output += ev.text; scheduleLane(ev.agent); }
    else if (ev.kind === "activity") { lane.activity.push(ev.text); updateActivity(ev.agent); }
    else if (ev.kind === "usage") {
      lane.usage = ev.usage;
      const slot = $(`[data-usage="${ev.agent}"]`);
      if (slot) slot.innerHTML = usageHTML(ev.usage);
      renderRunbar();
    }
    else if (ev.kind === "status") { Object.assign(lane, ev.lane); renderLane(ev.agent); renderRunbar(); renderAgentStatus(); }
  } else if (ev.type === "toast") {
    toast(ev.text, ev.level);
  }
}

function connectEvents() {
  const es = new EventSource(`/api/events?t=${encodeURIComponent(TOKEN)}`);
  let dropped = false;
  es.onmessage = (e) => { try { handleEvent(JSON.parse(e.data)); } catch (err) { console.error(err); } };
  es.onerror = () => { dropped = true; };
  es.onopen = () => {
    if (dropped) { dropped = false; loadState(); }
    if (typeof loadUpdate === "function") loadUpdate();  // news from before we were listening
  };
}

async function loadState() {
  try {
    const st = await api("/api/state");
    S.agents = st.agents;
    S.run = st.run;
    $("#vaultName").textContent = st.vaultName;
    S.vault = st.vault;
    updateHandoffs(st.handoffs);
    renderAgentStatus(); renderToggles(); renderRun();
    if (typeof renderBossSelect === "function") renderBossSelect();
  } catch (e) { toast(e.message, "error"); }
}

/* ---------------- board ---------------- */
const COLS = {
  ready: ["Ready", ""], "in-progress": ["In progress", "live"], review: ["Review", "warn"], blocked: ["Blocked", "bad"], done: ["Done", "ok"],
};

async function loadTasks() {
  try {
    const res = await api("/api/tasks");
    S.tasks = res.tasks;
    S.columns = res.columns;
    $("#taskCount").textContent = S.tasks.filter((t) => t.status !== "done").length || "";
    updateHandoffs(S.tasks.map((t) => t.file));
    renderBoard();
  } catch (e) { toast(e.message, "error"); }
}

function renderBoard() {
  const q = $("#taskSearch").value.trim().toLowerCase();
  const owner = $("#ownerFilter").value;
  const owners = [...new Set(S.tasks.map((t) => t.owner).filter(Boolean))];
  const ownerSel = $("#ownerFilter");
  const keep = ownerSel.value;
  ownerSel.innerHTML = `<option value="">All owners</option>` + owners.map((o) => `<option ${o === keep ? "selected" : ""}>${esc(o)}</option>`).join("");
  const visible = S.tasks.filter((t) => (!q || `${t.title} ${t.goal} ${t.file}`.toLowerCase().includes(q)) && (!owner || t.owner === owner));
  $("#board").innerHTML = S.columns.map((col) => {
    const cards = visible.filter((t) => t.status === col);
    const [label, dot] = COLS[col] || [col, ""];
    return `<section class="column" data-col="${col}">
      <header><span class="dot ${dot}"></span>${label}<span class="count">${cards.length}</span></header>
      <div class="column-cards">${cards.map((t) => `
        <div class="card" draggable="true" data-task="${esc(t.file)}">
          <b>${esc(t.title)}</b>
          ${t.goal ? `<p>${esc(t.goal)}</p>` : ""}
          <div class="meta">${ownerChip(t.owner)}${t.reviewer && t.reviewer !== "unassigned" ? `<span class="chip plain">Review: ${esc(t.reviewer)}</span>` : ""}
          <span class="file">${esc(t.file.replace(/\.md$/, ""))}</span>
          ${agentByOwner(t.owner) && col !== "done" ? `<button class="card-run" data-run-task="${esc(t.file)}" title="Send this task to ${esc(agentByOwner(t.owner).name)}">${ICON.play}Run</button>` : ""}</div>
        </div>`).join("") || `<div class="column-empty">Drop tasks here</div>`}
      </div></section>`;
  }).join("");
}

async function moveTask(file, status) {
  const task = S.tasks.find((t) => t.file === file);
  if (!task || task.status === status) return;
  const prev = task.status;
  task.status = status;
  renderBoard();
  try {
    await api(`/api/tasks/${encodeURIComponent(file)}`, { method: "PATCH", body: { status } });
    toast(`Moved to ${COLS[status][0]}`, "ok");
  } catch (e) {
    task.status = prev;
    renderBoard();
    toast(e.message, "error");
  }
}

function peopleOptions(current) {
  const base = ["unassigned", ...S.agents.map((a) => a.id), "me"];
  if (current && !base.includes(current)) base.push(current);
  return base.map((p) => `<option value="${esc(p)}" ${p === current ? "selected" : ""}>${esc(agentById(p)?.name || (p === "me" ? "Me" : p))}</option>`).join("");
}

async function openTask(file) {
  try {
    const t = await api(`/api/tasks/${encodeURIComponent(file)}`);
    const status = (t.meta.status || "ready").toLowerCase();
    const drawer = $("#drawer");
    drawer.innerHTML = `
      <header><h2>${esc(t.title)}</h2>
        ${agentByOwner(t.meta.owner) ? `<button class="btn small primary" data-run-task="${esc(t.file)}">${ICON.play}Run with ${esc(agentByOwner(t.meta.owner).name)}</button>` : ""}
        <button class="btn small ghost" data-handoff="${esc(t.file)}">Use as handoff</button>
        <button class="btn small ghost" data-obsidian="Tasks/${esc(t.file)}">${ICON.ext}Obsidian</button>
        <button class="icon-btn" data-close-drawer>${ICON.x}</button></header>
      <div class="props">
        <div class="field"><label>Status</label><select data-prop="status">${S.columns.map((c) => `<option value="${c}" ${c === status ? "selected" : ""}>${COLS[c][0]}</option>`).join("")}</select></div>
        <div class="field"><label>Owner</label><select data-prop="owner">${peopleOptions(t.meta.owner)}</select></div>
        <div class="field"><label>Reviewer</label><select data-prop="reviewer">${peopleOptions(t.meta.reviewer)}</select></div>
      </div>
      <div class="body md">${md(t.body)}</div>`;
    drawer.dataset.task = t.file;
    drawer.hidden = false;
  } catch (e) { toast(e.message, "error"); }
}

function newTaskModal() {
  openModal(`
    <form class="modal" id="taskForm">
      <h2>New task</h2>
      <p>Creates a note in <code>Tasks/</code> from your template, so every agent can pick it up.</p>
      <div class="field"><label>Title</label><input name="title" required placeholder="e.g. Add login rate limiting"></div>
      <div class="field"><label>Goal</label><textarea name="goal" placeholder="What needs to be true when this is done?"></textarea></div>
      <div class="field"><label>Scope (optional)</label><textarea name="scope" placeholder="Repo path, files this task may change, dependencies…" style="min-height:60px"></textarea></div>
      <div class="field-row">
        <div class="field"><label>Owner</label><select name="owner">${peopleOptions("unassigned")}</select></div>
        <div class="field"><label>Reviewer</label><select name="reviewer">${peopleOptions("unassigned")}</select></div>
      </div>
      <footer><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary">Create task</button></footer>
    </form>`);
  const form = $("#taskForm");
  form.title.focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const data = Object.fromEntries(new FormData(form));
      const t = await api("/api/tasks", { body: data });
      closeModal();
      toast(`Created ${t.file}`, "ok");
      await loadTasks();
    } catch (err) { toast(err.message, "error"); }
  });
}

/* ---------------- connectors ---------------- */
const GROUPS = [
  ["workspace", "This workspace", ".mcp.json — Claude Code loads it automatically when opened in this vault"],
  ["claude", "Claude Code", "~/.claude.json"],
  ["codex", "Codex", "~/.codex/config.toml"],
  ["antigravity", "Antigravity", "~/.gemini/config/mcp_config.json"],
  ["copilot", "GitHub Copilot", "~/.copilot/mcp-config.json"],
];

async function loadConnectors() {
  try {
    const res = await api("/api/connectors");
    S.connectors = res.connectors;
    S.presets = res.presets;
    $("#connCount").textContent = S.connectors.length || "";
    renderConnectors();
    renderConnPill();
  } catch (e) { toast(e.message, "error"); }
}

function healthHTML(c) {
  const h = S.health[c.id];
  if (!h) return `<span class="dot"></span>Not checked`;
  if (h.state === "testing") return `<span class="spinner"></span>Checking…`;
  if (h.ok) return `<span class="dot ok"></span>Healthy · ${h.tools.length} tools · ${h.ms} ms${h.server ? ` · ${esc(h.server)}` : ""}`;
  if (h.auth) return `<span class="dot warn"></span><span>${esc(h.error)}</span>`;
  return `<span class="dot bad"></span><span class="err" title="${esc(h.error)}">${esc(h.error)}</span>`;
}

function connCard(c) {
  const h = S.health[c.id];
  const cmd = c.transport === "stdio" ? [c.command, ...c.args].join(" ") : c.url;
  const agent = agentById(c.source);
  return `<div class="conn" data-conn="${esc(c.id)}">
    <div class="conn-top">
      <span class="avatar" style="--agent:${agent?.color || "var(--accent)"};width:28px;height:28px;font-size:12px">${esc(c.name[0].toUpperCase())}</span>
      <b>${esc(c.name)}</b>
      <span class="spacer"></span>
      ${c.enabled ? "" : `<span class="badge off">Disabled</span>`}
      <span class="badge ${c.transport === "http" ? "http" : ""}">${c.transport === "http" ? "Remote" : "Local"}</span>
    </div>
    <div class="cmd mono" title="${esc(cmd)}">${esc(cmd) || "—"}</div>
    ${(() => {
      const keys = [...c.envKeys, ...c.headerKeys];
      if (!keys.length) return "";
      const lock = ICON.lock.replace("<svg", '<svg style="width:10px;height:10px;vertical-align:-1px"');
      return `<div class="tools" title="Values stay hidden: ${esc(keys.join(", "))}">${keys.slice(0, 3).map((k) => `<span>${lock} ${esc(k)}</span>`).join("")}${keys.length > 3 ? `<span>+${keys.length - 3} more</span>` : ""}</div>`;
    })()}
    <div class="health">${healthHTML(c)}</div>
    ${h?.ok && h.tools.length ? `<div class="tools">${h.tools.slice(0, 14).map((t) => `<span>${esc(t)}</span>`).join("")}${h.tools.length > 14 ? `<span>+${h.tools.length - 14}</span>` : ""}</div>` : ""}
    <div class="conn-actions">
      <button class="btn small ghost" data-test="${esc(c.id)}" ${h?.state === "testing" ? "disabled" : ""}>${ICON.pulse}Check</button>
      ${c.editable ? `<button class="btn small ghost danger" data-remove-conn="${esc(c.name)}">${ICON.trash}Remove</button>` : ""}
      <span class="spacer"></span><small class="muted" style="font-size:11px;align-self:center">${esc(c.origin)}</small>
    </div></div>`;
}

function renderConnectors() {
  $("#connectors").innerHTML = GROUPS.map(([key, label, file]) => {
    const list = S.connectors.filter((c) => c.source === key);
    const agent = agentById(key);
    return `<section class="conn-group">
      <header>${agent ? `<span class="avatar" style="--agent:${agent.color};width:24px;height:24px;font-size:11px">${esc(agent.name[0])}</span>` : `<img src="/icon.svg" style="width:24px;border-radius:7px">`}
        <h2>${label}</h2><small>${esc(file)}</small><span class="spacer"></span><small>${list.length} connector${list.length === 1 ? "" : "s"}</small></header>
      ${list.length ? `<div class="conn-grid">${list.map(connCard).join("")}</div>`
        : `<div class="conn-empty">${key === "workspace" ? "No shared connectors yet. Add one to give every agent working in this vault the same tools." : `No MCP servers configured for ${label}.`}</div>`}
    </section>`;
  }).join("");
}

async function testConnector(id) {
  S.health[id] = { state: "testing" };
  renderConnectors();
  try { S.health[id] = await api("/api/connectors/test", { body: { id } }); }
  catch (e) { S.health[id] = { ok: false, error: e.message }; }
  renderConnectors();
}

async function testAll() {
  const queue = S.connectors.filter((c) => c.enabled).map((c) => c.id);
  const worker = async () => { while (queue.length) await testConnector(queue.shift()); };
  await Promise.all([worker(), worker(), worker()]);
  const ok = S.connectors.filter((c) => S.health[c.id]?.ok).length;
  toast(`${ok} of ${S.connectors.length} connectors healthy`, ok === S.connectors.length ? "ok" : "");
}

function addConnectorModal() {
  openModal(`
    <form class="modal wide" id="connForm">
      <h2>Add a connector</h2>
      <p>Saved to this vault's <code>.mcp.json</code>. Pick a preset or describe your own MCP server.</p>
      <div class="presets">${S.presets.map((p, i) => `<button type="button" class="preset" data-preset="${i}"><b>${esc(p.label)}</b><small>${esc(p.about)}</small></button>`).join("")}</div>
      <div class="field"><label>Transport</label><div class="segmented" id="transport"><button type="button" class="on" data-t="stdio">Local command</button><button type="button" data-t="http">Remote URL</button></div></div>
      <div class="field"><label>Name</label><input name="name" required placeholder="e.g. github"></div>
      <div data-show="stdio">
        <div class="field"><label>Command</label><input name="command" placeholder="npx"></div>
        <div class="field"><label>Arguments (one per line)</label><textarea name="args" placeholder="-y&#10;@modelcontextprotocol/server-filesystem"></textarea></div>
        <div class="field"><label>Environment (KEY=value per line — stays local)</label><textarea name="env" style="min-height:56px" placeholder="API_KEY=…"></textarea></div>
      </div>
      <div data-show="http" hidden>
        <div class="field"><label>URL</label><input name="url" placeholder="https://example.com/mcp"></div>
        <div class="field"><label>Headers (Name: value per line)</label><textarea name="headers" style="min-height:56px" placeholder="Authorization: Bearer …"></textarea></div>
      </div>
      <footer><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary">Add & check</button></footer>
    </form>`);
  const form = $("#connForm");
  let transport = "stdio";
  const setTransport = (t) => {
    transport = t;
    $$("#transport button").forEach((b) => b.classList.toggle("on", b.dataset.t === t));
    $$("[data-show]", form).forEach((el) => { el.hidden = el.dataset.show !== t; });
  };
  $("#transport").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setTransport(b.dataset.t); });
  form.addEventListener("click", (e) => {
    const b = e.target.closest("[data-preset]");
    if (!b) return;
    const p = S.presets[+b.dataset.preset];
    $$(".preset", form).forEach((x) => x.classList.toggle("active", x === b));
    setTransport(p.type);
    form.name.value = p.name;
    form.command.value = p.command || "";
    form.args.value = (p.args || []).join("\n");
    form.url.value = p.url || "";
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pairs = (text, sep) => Object.fromEntries(text.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
      const i = l.indexOf(sep); return i > 0 ? [l.slice(0, i).trim(), l.slice(i + 1).trim()] : [l, ""];
    }));
    const body = transport === "http"
      ? { name: form.name.value, type: "http", url: form.url.value.trim(), headers: pairs(form.headers.value, ":") }
      : { name: form.name.value, type: "stdio", command: form.command.value.trim(), args: form.args.value.split("\n").map((s) => s.trim()).filter(Boolean), env: pairs(form.env.value, "=") };
    try {
      const res = await api("/api/connectors", { body });
      S.connectors = res.connectors;
      closeModal();
      renderConnectors();
      toast(`Added ${body.name}`, "ok");
      testConnector(`workspace:project:${body.name.trim()}`);
    } catch (err) { toast(err.message, "error"); }
  });
}

/* ---------------- history ---------------- */
async function loadMissions() {
  try {
    S.missions = (await api("/api/missions")).missions;
    renderHistory();
    if (!S.activeMission && S.missions[0]) openMission(S.missions[0].file);
  } catch (e) { toast(e.message, "error"); }
}

function renderHistory() {
  const q = $("#historySearch").value.trim().toLowerCase();
  const list = S.missions.filter((m) => !q || m.summary.toLowerCase().includes(q) || m.file.toLowerCase().includes(q));
  $("#historyList").innerHTML = list.map((m) => `
    <button class="hist ${m.file === S.activeMission ? "active" : ""}" data-mission="${esc(m.file)}">
      <time>${fmtDate(m.modified)}</time>
      <p>${esc(m.summary || m.file)}</p>
      <div class="meta">${m.agents.map((a) => `<span class="status ${statusClass(a.status)}"><i></i>${esc(a.name)}</span>`).join("")}
        ${m.tokens ? `<span class="usage">${fmtTok(m.tokens)} tokens${m.cost != null ? ` · <span class="cost">${fmtCost(m.cost)}</span>` : ""}</span>` : ""}</div>
    </button>`).join("") || `<div class="empty">No missions yet.</div>`;
}

async function openMission(file) {
  S.activeMission = file;
  renderHistory();
  try {
    const m = await api(`/api/missions/${encodeURIComponent(file)}`);
    $("#historyReader").innerHTML = `<div class="reader-bar"><button class="btn small ghost" data-copy-mission>${ICON.copy}Copy markdown</button>
      <button class="btn small" data-obsidian="Missions/${esc(m.file)}">${ICON.ext}Open in Obsidian</button>
      ${S.missions.find((x) => x.file === file)?.talk ? `<button class="btn small primary" data-talk-mission="${esc(file)}">Talk to the boss</button>` : ""}</div>${md(m.body)}`;
    $("#historyReader").dataset.raw = m.body;
  } catch (e) { toast(e.message, "error"); }
}

/* ---------------- memory ---------------- */
async function loadMemory() {
  if ($("#memoryInput").value && $("#memoryInput").value !== S.memorySaved) return;
  try {
    const { text } = await api("/api/memory");
    S.memorySaved = text;
    $("#memoryInput").value = text;
    renderMemory();
  } catch (e) { toast(e.message, "error"); }
}

function renderMemory() {
  const text = $("#memoryInput").value;
  $("#memoryPreview").innerHTML = md(text);
  $("#memoryState").textContent = text === S.memorySaved ? "Saved" : "Unsaved changes";
}

async function saveMemory() {
  const text = $("#memoryInput").value;
  try {
    await api("/api/memory", { method: "PUT", body: { text } });
    S.memorySaved = text;
    renderMemory();
    toast("Memory saved — every agent sees it on the next mission", "ok");
  } catch (e) { toast(e.message, "error"); }
}

/* ---------------- modal / drawer ---------------- */
function openModal(html) {
  const m = $("#modal");
  m.innerHTML = html;
  m.hidden = false;
}
function closeModal() { $("#modal").hidden = true; $("#modal").innerHTML = ""; }
function closeDrawer() { $("#drawer").hidden = true; }

/* ---------------- wiring ---------------- */
function wire() {
  $("#nav").addEventListener("click", (e) => { const b = e.target.closest("button[data-view]"); if (b) setView(b.dataset.view); });
  $("#refreshAgents").addEventListener("click", async () => {
    S.agents = []; renderAgentStatus();
    try { S.agents = (await api("/api/agents/refresh", { body: {} })).agents; renderAgentStatus(); renderToggles(); renderLanes(); toast("Agents re-detected", "ok"); }
    catch (e) { toast(e.message, "error"); }
  });
  $("#openVault").addEventListener("click", () => api("/api/open", { body: { target: "vault" } }).catch((e) => toast(e.message, "error")));
  $("#openFolder").addEventListener("click", () => api("/api/open", { body: { target: "folder" } }).catch((e) => toast(e.message, "error")));
  const applyTheme = (t) => {
    document.documentElement.dataset.theme = t;
    $("#themeToggle span").textContent = t === "dark" ? "Light mode" : "Dark mode";
    store.set("theme", t);
  };
  applyTheme(store.get("theme", "dark"));
  $("#themeToggle").addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));

  // "More" menu: the less used screens and tools, in a flyout beside the sidebar
  const moreBtn = $("#moreBtn"), moreMenu = $("#moreMenu");
  const closeMore = (focusBack) => {
    if (moreMenu.hidden) return;
    moreMenu.hidden = true;
    moreBtn.setAttribute("aria-expanded", "false");
    moreBtn.classList.toggle("open", false);
    if (focusBack) moreBtn.focus();
  };
  const openMore = () => {
    moreMenu.hidden = false;
    moreBtn.setAttribute("aria-expanded", "true");
    moreBtn.classList.toggle("open", true);
    const b = moreBtn.getBoundingClientRect(), side = $(".sidebar").getBoundingClientRect();
    moreMenu.style.left = `${side.right + 6}px`;
    moreMenu.style.top = `${Math.max(8, Math.min(b.top - 6, innerHeight - moreMenu.offsetHeight - 8))}px`;
    (moreMenu.querySelector("button.active") || moreMenu.querySelector("button")).focus();
  };
  moreBtn.addEventListener("click", (e) => { e.stopPropagation(); if (moreMenu.hidden) openMore(); else closeMore(); });
  moreMenu.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.view) setView(b.dataset.view);
    if (b.id !== "themeToggle") closeMore();  // the theme item stays open so the switch is visible
  });
  moreMenu.addEventListener("keydown", (e) => {
    const items = $$("#moreMenu button");
    const i = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      items[(i + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus();
    } else if (e.key === "Escape") { e.stopPropagation(); closeMore(true); }
    else if (e.key === "Tab") closeMore();
  });
  document.addEventListener("click", (e) => { if (!e.target.closest("#moreMenu")) closeMore(); });
  addEventListener("resize", () => closeMore());
  // A running image job shows its dot on More while Images is tucked inside it.
  new MutationObserver(() => { $("#moreBadge").hidden = $("#imageBadge").hidden; })
    .observe($("#imageBadge"), { attributes: true, attributeFilter: ["hidden"] });

  // fold the agents list
  const applyFold = (folded) => {
    $(".sidebar").classList.toggle("agents-folded", folded);
    $("#agentsFold").setAttribute("aria-expanded", String(!folded));
    store.set("agentsFolded", folded);
  };
  applyFold(store.get("agentsFolded", false));
  $("#agentsFold").addEventListener("click", () => applyFold(!$(".sidebar").classList.contains("agents-folded")));

  // collapsible sidebar: icons only; labels become tooltips
  const applySide = (collapsed) => {
    $(".app").classList.toggle("side-collapsed", collapsed);
    const label = collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)";
    $("#sideToggle").title = label;
    $("#sideToggle").setAttribute("aria-label", label);
    $$("#nav button").forEach((b) => {
      if (!b.dataset.label) b.dataset.label = b.textContent.trim().replace(/\s*\d+$/, "");
      if (collapsed) b.title = b.dataset.label; else b.removeAttribute("title");
    });
    store.set("sideCollapsed", collapsed);
  };
  applySide(store.get("sideCollapsed", false));
  $("#sideToggle").addEventListener("click", () => applySide(!$(".app").classList.contains("side-collapsed")));
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "b" && !e.target.closest("input, textarea, [contenteditable]")) {
      e.preventDefault();
      applySide(!$(".app").classList.contains("side-collapsed"));
    }
  });

  // composer
  const input = $("#missionInput");
  input.value = store.get("draft", "");
  input.addEventListener("input", () => { autosize(); store.set("draft", input.value); });
  autosize();
  $("#runBtn").addEventListener("click", startRun);
  $("#prepareBtn").addEventListener("click", prepare);
  $("#stopBtn").addEventListener("click", () => api("/api/stop", { body: {} }).then(() => toast("Stopping agents…")).catch((e) => toast(e.message, "error")));
  $("#viewReportBtn").addEventListener("click", () => { S.activeMission = S.run.report; setView("history"); openMission(S.run.report); });
  $("#obsidianReportBtn").addEventListener("click", () => api("/api/open", { body: { path: `Missions/${S.run.report}` } }));
  $("#compareBtn").addEventListener("click", () => compareDiffs());
  $("#attachBtn").addEventListener("click", () => $("#fileInput").click());
  $("#fileInput").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  $("#agentToggles").addEventListener("click", (e) => {
    const b = e.target.closest("[data-agent]");
    if (!b) return;
    const id = b.dataset.agent;
    S.selected.has(id) ? S.selected.delete(id) : S.selected.add(id);
    store.set("selected", [...S.selected]);
    renderToggles();
    if (!runActive()) renderLanes();
  });
  $("#attachments").addEventListener("click", (e) => {
    const rm = e.target.closest("[data-remove]");
    if (rm) return removePhoto(rm.dataset.remove);
    const img = e.target.closest(".thumb img");
    if (img) openModal(`<img class="lightbox" src="${img.src}" data-close>`);
  });
  $("#lanes").addEventListener("input", (e) => {
    const el = e.target.closest("[data-angle]");
    if (el) { S.angles[el.dataset.angle] = el.value; store.set("angles", S.angles); }
  });
  $("#lanes").addEventListener("change", (e) => {
    const m = e.target.closest("[data-model]");
    const f = e.target.closest("[data-effort]");
    if (!m && !f) return;
    const id = (m || f).dataset.model || (m || f).dataset.effort;
    const entry = (S.models[id] = S.models[id] || {});
    if (m) {
      entry.model = m.value;
      const model = agentById(id)?.models?.find((x) => x.id === (m.value || agentById(id).defaultModel));
      if (entry.effort && !(model?.efforts || []).includes(entry.effort)) entry.effort = "";
    } else entry.effort = f.value;
    store.set("models", S.models);
    renderLane(id);
  });

  // connector picker
  $("#connPill").addEventListener("click", (e) => {
    e.stopPropagation();
    const pop = $("#connPopover");
    if (pop.hidden) { renderConnPopover(); pop.hidden = false; } else pop.hidden = true;
  });
  $("#connPopover").addEventListener("click", (e) => {
    e.stopPropagation();
    if (e.target.closest("[data-pick-none]")) { S.connSel.clear(); store.set("connSel", []); renderConnPopover(); renderConnPill(); }
    if (e.target.closest("[data-goto-conn]")) { $("#connPopover").hidden = true; setView("connectors"); }
  });
  $("#connPopover").addEventListener("change", (e) => {
    const box = e.target.closest("[data-pick]");
    if (!box) return;
    box.checked ? S.connSel.add(box.dataset.pick) : S.connSel.delete(box.dataset.pick);
    store.set("connSel", [...S.connSel]);
    renderConnPill();
  });
  document.addEventListener("click", () => { $("#connPopover").hidden = true; });
  $("#lanes").addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy-lane]");
    if (b) copyText(S.run?.lanes?.[b.dataset.copyLane]?.output || "", "Reply copied");
  });

  // drag & drop + paste
  let depth = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  window.addEventListener("dragenter", (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth++; $("#dropOverlay").classList.add("show"); });
  window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("dragleave", (e) => { if (!hasFiles(e)) return; depth = Math.max(0, depth - 1); if (!depth) $("#dropOverlay").classList.remove("show"); });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    $("#dropOverlay").classList.remove("show");
    if ($("#view-images").classList.contains("active")) return addImageRefs(e.dataTransfer.files);
    setView("mission");
    addFiles(e.dataTransfer.files);
  });
  document.addEventListener("paste", (e) => {
    const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    if ($("#view-images").classList.contains("active")) { e.preventDefault(); return addImageRefs(files); }
    if (!$("#view-mission").classList.contains("active")) return;
    e.preventDefault();
    addFiles(files);
  });

  // keyboard
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && $("#view-mission").classList.contains("active")) { e.preventDefault(); startRun(); }
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && $("#view-images").classList.contains("active")) { e.preventDefault(); generateImage(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && $("#view-memory").classList.contains("active")) { e.preventDefault(); saveMemory(); }
    if (e.key === "Escape") { if (!$("#modal").hidden) closeModal(); else closeDrawer(); }
  });

  // board
  $("#newTaskBtn").addEventListener("click", newTaskModal);
  $("#taskSearch").addEventListener("input", renderBoard);
  $("#ownerFilter").addEventListener("change", renderBoard);
  const board = $("#board");
  board.addEventListener("dragstart", (e) => {
    const card = e.target.closest(".card");
    if (!card) return;
    e.dataTransfer.setData("text/task", card.dataset.task);
    e.dataTransfer.effectAllowed = "move";
    card.classList.add("dragging");
  });
  board.addEventListener("dragend", (e) => { e.target.closest?.(".card")?.classList.remove("dragging"); $$(".column").forEach((c) => c.classList.remove("drag-over")); });
  board.addEventListener("dragover", (e) => {
    const col = e.target.closest(".column");
    if (!col || !e.dataTransfer.types.includes("text/task")) return;
    e.preventDefault();
    $$(".column").forEach((c) => c.classList.toggle("drag-over", c === col));
  });
  board.addEventListener("drop", (e) => {
    const col = e.target.closest(".column");
    const file = e.dataTransfer.getData("text/task");
    $$(".column").forEach((c) => c.classList.remove("drag-over"));
    if (col && file) { e.preventDefault(); moveTask(file, col.dataset.col); }
  });
  board.addEventListener("click", (e) => {
    const run = e.target.closest("[data-run-task]");
    if (run) return runTask(run.dataset.runTask);
    const card = e.target.closest(".card");
    if (card) openTask(card.dataset.task);
  });

  // drawer
  $("#drawer").addEventListener("change", async (e) => {
    const sel = e.target.closest("[data-prop]");
    if (!sel) return;
    const file = $("#drawer").dataset.task;
    try {
      await api(`/api/tasks/${encodeURIComponent(file)}`, { method: "PATCH", body: { [sel.dataset.prop]: sel.value } });
      toast("Task updated", "ok");
      loadTasks();
    } catch (err) { toast(err.message, "error"); }
  });

  // connectors
  $("#addConnBtn").addEventListener("click", addConnectorModal);
  $("#testAllBtn").addEventListener("click", testAll);
  $("#connectors").addEventListener("click", async (e) => {
    const t = e.target.closest("[data-test]");
    if (t) return testConnector(t.dataset.test);
    const r = e.target.closest("[data-remove-conn]");
    if (r && confirm(`Remove ${r.dataset.removeConn} from this vault's .mcp.json?`)) {
      try { S.connectors = (await api(`/api/connectors/${encodeURIComponent(r.dataset.removeConn)}`, { method: "DELETE" })).connectors; renderConnectors(); toast("Connector removed", "ok"); }
      catch (err) { toast(err.message, "error"); }
    }
  });

  // history & memory
  $("#historySearch").addEventListener("input", renderHistory);
  $("#historyList").addEventListener("click", (e) => { const b = e.target.closest("[data-mission]"); if (b) openMission(b.dataset.mission); });
  $("#memoryInput").addEventListener("input", renderMemory);
  $("#saveMemoryBtn").addEventListener("click", saveMemory);

  // global delegated actions
  document.addEventListener("click", (e) => {
    const t = e.target;
    if (t.closest("[data-close]") || t === $("#modal")) return closeModal();
    if (t.closest("[data-close-drawer]")) return closeDrawer();
    const copy = t.closest("[data-copy]");
    if (copy) return copyText(copy.dataset.copy, "Prompt copied");
    if (t.closest("[data-copy-mission]")) return copyText($("#historyReader").dataset.raw || "", "Report copied");
    const obs = t.closest("[data-obsidian]");
    if (obs) return api("/api/open", { body: { path: obs.dataset.obsidian } }).catch((err) => toast(err.message, "error"));
    const rt = t.closest("#drawer [data-run-task]");
    if (rt) { closeDrawer(); return runTask(rt.dataset.runTask); }
    const ho = t.closest("[data-handoff]");
    if (ho) {
      closeDrawer();
      setView("mission");
      $("#handoffSelect").value = ho.dataset.handoff;
      $("#missionInput").focus();
      toast("Task attached as handoff context", "ok");
    }
  });
}

async function init() {
  wire();
  renderAgentStatus();
  await loadState();
  connectEvents();
  loadTasks();
  loadConnectors();
  setView(store.get("view", "mission"));
  setInterval(tickTimers, 1000);
  setInterval(() => api("/api/heartbeat", { body: {} }).catch(() => {}), 5000);
  api("/api/heartbeat", { body: {} }).catch(() => {});
  $("#missionInput").focus();
}

init();
