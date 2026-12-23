"use strict";
/* Mission Control — Skills: every skill on this PC in one list. Loaded after app.js and features.js. */

Object.assign(S, { skills: { list: [], groups: {}, scanning: false, scanned: 0, q: "", group: "yours", sel: null } });

async function loadSkills() {
  try { applySkills(await api("/api/skills")); } catch (e) { toast(e.message, "error"); }
}

function applySkills(data) {
  Object.assign(S.skills, { list: data.skills, groups: data.groups, scanning: data.scanning, scanned: data.scanned });
  if (S.teamInfo) { S.teamInfo.skillsOn = data.skills.filter((s) => s.on).length; }
  renderSkills();
}

function shownSkills() {
  const { list, q: query, group } = S.skills;
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return list.filter((s) => (words.length || group === "all" || s.group === group)
    && words.every((w) => `${s.name} ${s.about} ${s.source}`.toLowerCase().includes(w)));
}

const kTokens = (n) => n >= 950 ? `${Math.round(n / 1000)}k tokens` : "under 1k tokens";

function renderSkills() {
  const { list, groups, scanning } = S.skills;
  const count = (g) => list.filter((s) => g === "all" || s.group === g).length;
  $("#skillTabs").innerHTML = [...Object.entries(groups), ["all", "All"]].map(([id, label]) =>
    `<button data-skill-group="${id}" class="${id === S.skills.group ? "on" : ""}" aria-pressed="${id === S.skills.group}">${esc(label)} <span class="muted">${count(id)}</span></button>`).join("");
  $("#skillSummary").textContent = `${list.filter((s) => s.on).length} of ${list.length} skills are on. For every job, the app shows a worker the few that fit and the worker picks what to use.`;
  $("#skillScan").disabled = scanning;
  $("#skillScan").textContent = scanning ? "Searching…" : "Search this PC again";
  const shown = shownSkills();
  const on = shown.filter((s) => s.on).length;
  $("#skillBulk").innerHTML = shown.length ? `<span>${shown.length} shown, ${on} on</span>
    <button class="link" data-skill-all="on" ${on === shown.length ? "disabled" : ""}>Turn all on</button>
    <button class="link" data-skill-all="off" ${on ? "" : "disabled"}>Turn all off</button>` : "";
  $("#skillList").innerHTML = shown.map((s) => `
    <li class="sk ${s.on ? "" : "off"} ${s.id === S.skills.sel ? "active" : ""}">
      <label class="sk-switch" title="${s.on ? "On: missions may use it" : "Off: missions ignore it"}"><input type="checkbox" role="switch" data-skill-on="${esc(s.id)}" ${s.on ? "checked" : ""} aria-label="Use ${esc(s.name)} in missions"><i></i></label>
      <button class="sk-main" data-skill-open="${esc(s.id)}"><b>${esc(s.name)}</b><span>${esc(s.about || "No description")}</span>
        <small>${esc(s.source)} · ${kTokens(s.tokens)}${s.copies > 1 ? ` · ${s.copies} versions, newest shown` : ""}</small></button>
    </li>`).join("") || `<li class="sk-none">${list.length ? "No skill matches." : scanning ? "Searching this PC…" : "No skills found."}</li>`;
}

async function openSkill(id) {
  const s = S.skills.list.find((x) => x.id === id);
  if (!s) return;
  S.skills.sel = id;
  renderSkills();
  const box = $("#skillText");
  box.innerHTML = `<div class="empty"><span class="spinner"></span></div>`;
  try {
    const { text, path } = await api(`/api/skills/text?id=${encodeURIComponent(id)}`);
    if (S.skills.sel !== id) return;
    box.innerHTML = `<header><h2>${esc(s.name)}</h2><button class="btn small ghost" data-skill-folder="${esc(id)}">Open folder</button></header>
      <p class="sk-path"><code title="${esc(path)}">${esc(path)}</code></p>
      <div class="md">${md(text.replace(/^\s*---\s*\r?\n[\s\S]*?\r?\n---\s*\r?\n/, ""))}</div>`;
    box.scrollTop = 0;
  } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

async function switchSkills(ids, on) {
  try { applySkills(await api("/api/skills/switch", { body: { ids, on } })); } catch (e) { toast(e.message, "error"); renderSkills(); }
}

(function wireSkills() {
  const view = $("#view-skills");
  $("#skillSearch").addEventListener("input", (e) => { S.skills.q = e.target.value; renderSkills(); });
  view.addEventListener("click", async (e) => {
    const t = e.target;
    const group = t.closest("[data-skill-group]");
    if (group) { S.skills.group = group.dataset.skillGroup; S.skills.q = $("#skillSearch").value = ""; return renderSkills(); }
    const open = t.closest("[data-skill-open]");
    if (open) return openSkill(open.dataset.skillOpen);
    const all = t.closest("[data-skill-all]");
    if (all) return switchSkills(shownSkills().map((s) => s.id), all.dataset.skillAll === "on");
    const folder = t.closest("[data-skill-folder]");
    if (folder) return api("/api/open", { body: { target: "skill", id: folder.dataset.skillFolder } }).catch((err) => toast(err.message, "error"));
    if (t.closest("#skillScan")) {
      S.skills.scanning = true; renderSkills();
      try { await api("/api/skills/scan", { body: {} }); } catch (err) { toast(err.message, "error"); }
    }
  });
  view.addEventListener("change", (e) => { if (e.target.dataset.skillOn) switchSkills([e.target.dataset.skillOn], e.target.checked); });
  if (view.classList.contains("active")) loadSkills();
})();
