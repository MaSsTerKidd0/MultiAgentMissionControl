"use strict";
/* Mission Control — results: what a mission created and changed, and a pane at the side that shows it in tabs.
   Loaded after app.js and features.js, before team.js. */

Object.assign(S, { viewer: { run: null, tabs: [], active: null } });

const FILE_ICON = '<svg viewBox="0 0 24 24"><path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/></svg>';
const APP_ICON = '<svg viewBox="0 0 24 24"><path d="M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0V7zM12 16v5"/></svg>';
const baseName = (file) => file.split("/").pop();
const countsHTML = (r) => r.add || r.del ? `<span class="rs-count"><b class="plus">+${r.add}</b> <b class="minus">−${r.del}</b></span>` : "";

/* ================= the box under the boss's answer ================= */
function resultsHTML(run) {
  if (runActive() || (!run.results?.length && !run.app_changes?.length)) return "";
  const pictures = run.repo ? [] : run.results.filter((r) => IMG_FILE.test(r.file));
  const rest = run.results.filter((r) => !pictures.includes(r));
  const apps = [...new Set(run.app_changes.map((c) => c.app))];
  const word = { created: "Created", changed: "Changed", deleted: "Deleted" };
  return `<section class="rs" aria-label="Results">
    <h3>Results</h3>
    ${pictures.length ? `<div class="rs-pics">${pictures.map((r) => `<button data-view-file="${esc(r.file)}"><img src="${esc(fileUrl(r.file))}" alt="${esc(r.note || baseName(r.file))}" loading="lazy">
      <span>${esc(r.note || baseName(r.file))}</span></button>`).join("")}</div>` : ""}
    ${rest.length || apps.length ? `<ul class="rs-list">
      ${apps.map((app) => { const n = run.app_changes.filter((c) => c.app === app).length; return `<li><button data-view-app="${esc(app)}">${APP_ICON}<span class="rs-name"><b>${esc(app)}</b><small>Changes made in the app</small></span>
        <span class="chip mc">${n} step${n === 1 ? "" : "s"}</span></button></li>`; }).join("")}
      ${rest.slice(0, 60).map((r) => `<li><button data-view-file="${esc(r.file)}">${FILE_ICON}<span class="rs-name"><b>${esc(run.repo ? r.file : baseName(r.file))}</b>${r.note ? `<small>${esc(r.note)}</small>` : ""}</span>
        ${countsHTML(r)}<span class="chip ${r.kind === "changed" ? "mc" : "plain"}">${word[r.kind]}</span></button></li>`).join("")}</ul>
      ${rest.length > 60 ? `<p class="small-note muted">and ${rest.length - 60} more files</p>` : ""}` : ""}
  </section>`;
}

/* ================= the pane ================= */
function openTab(tab) {
  const v = S.viewer;
  if (v.run !== S.run.id) Object.assign(v, { run: S.run.id, tabs: [] });
  const known = v.tabs.find((t) => t.id === tab.id);
  if (!known) v.tabs.push(tab);
  v.active = tab.id;
  renderViewer();
  return known || tab;
}

async function viewFile(file) {
  const tab = openTab({ id: `file:${file}`, title: baseName(file), file });
  try {
    tab.data = await api(`/api/team/file?run=${encodeURIComponent(S.run.id)}&file=${encodeURIComponent(file)}`);
    // a changed file opens on what changed; a new one on itself
    const result = S.run.results?.find((r) => r.file === file);
    tab.mode ||= tab.data.diff && (result?.kind !== "created" || !tab.data.text) ? "diff" : "file";
  } catch (e) { tab.error = e.message; }
  if (S.viewer.active === tab.id) renderViewer();
}

function closeTab(id) {
  const v = S.viewer, i = v.tabs.findIndex((t) => t.id === id);
  if (i < 0) return;
  v.tabs.splice(i, 1);
  if (v.active === id) v.active = (v.tabs[i] || v.tabs[i - 1])?.id || null;
  renderViewer();
}

function renderViewer() {
  const v = S.viewer, open = v.tabs.length > 0 && S.run?.id === v.run;
  $("#viewer").hidden = !open;
  $("main").classList.toggle("with-viewer", open);
  if (!open) return;
  const tab = v.tabs.find((t) => t.id === v.active) || v.tabs[0];
  $("#viewerTabs").innerHTML = v.tabs.map((t) => `<div class="vw-tab ${t === tab ? "on" : ""}"><button role="tab" aria-selected="${t === tab}" data-vw-tab="${esc(t.id)}" title="${esc(t.file || t.title)}">${esc(t.title)}</button>
    <button data-vw-close="${esc(t.id)}" aria-label="Close ${esc(t.title)}">${ICON.x}</button></div>`).join("");
  $("#viewerBody").innerHTML = tab.app ? appTabHTML(tab.app) : fileTabHTML(tab);
  $("#viewerTabs .on")?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

function appTabHTML(app) {
  const steps = S.run.app_changes.filter((c) => c.app === app), jobs = [...new Set(steps.map((c) => c.job))];
  return `<div class="vw-head"><div><h2>${esc(app)}</h2><p>Every change the team made in this app, in order. Open the app to see the result.</p></div></div>
    <div class="vw-scroll">${jobs.map((job) => `<h3 class="vw-job">${esc(job)}</h3><ol class="vw-steps">${steps.filter((c) => c.job === job).map((c) =>
      `<li><b>${esc(c.tool.replace(/_/g, " "))}</b>${c.detail ? `<code>${esc(c.detail)}</code>` : ""}</li>`).join("")}</ol>`).join("")}</div>`;
}

function fileTabHTML(tab) {
  const d = tab.data;
  if (tab.error) return `<div class="empty">${esc(tab.error)}</div>`;
  if (!d) return `<div class="empty"><span class="spinner"></span></div>`;
  const note = S.run.results?.find((r) => r.file === tab.file)?.note;
  const modes = [d.diff && ["diff", "What changed"], (d.text || d.kind === "picture") && ["file", d.kind === "markdown" ? "Read" : d.kind === "picture" ? "Picture" : "File"], d.kind === "markdown" && ["raw", "Source"]].filter(Boolean);
  const mode = modes.some(([m]) => m === tab.mode) ? tab.mode : modes[0]?.[0];
  let body;
  if (mode === "diff") body = `${d.before ? `<p class="vw-note">Compared with the version before, <code>${esc(d.before)}</code></p>` : ""}<div class="diff-box">${diffHTML(d.diff)}</div>`;
  else if (d.kind === "picture") body = `<div class="vw-picture"><img src="${esc(fileUrl(tab.file))}" alt="${esc(note || tab.title)}"></div>`;
  else if (d.kind === "markdown" && mode === "file") body = `<div class="md vw-read">${md(d.text)}</div>`;
  else if (d.text) body = `<div class="vw-code">${d.text.split("\n").map((l) => `<div>${esc(l) || " "}</div>`).join("")}</div>`;
  else body = `<div class="empty">${d.exists ? d.size ? "This kind of file can't be shown here." : "This file is empty." : "This file was deleted."}</div>`;
  return `<div class="vw-head"><div><h2>${esc(tab.title)}</h2><p>${note ? `${esc(note)}<br>` : ""}<code>${esc(tab.file)}</code></p></div>
      <div class="vw-actions">${modes.length > 1 ? `<div class="segmented">${modes.map(([m, l]) => `<button data-vw-mode="${m}" class="${m === mode ? "on" : ""}" aria-pressed="${m === mode}">${l}</button>`).join("")}</div>` : ""}
        ${d.text ? `<button class="btn small ghost" data-vw-copy>Copy</button>` : ""}
        ${d.exists && d.opens ? `<button class="btn small ghost" data-vw-open>Open</button>` : ""}
        ${d.exists ? `<button class="btn small ghost" data-vw-show>Show in folder</button>` : ""}</div></div>
    <div class="vw-scroll">${body}${d.cut && mode !== "diff" ? `<p class="vw-note">Only the beginning is shown. Open the file to see all of it.</p>` : ""}</div>`;
}

(function wireViewer() {
  document.addEventListener("click", (e) => {
    const file = e.target.closest("[data-view-file]");
    if (file) return viewFile(file.dataset.viewFile);
    const app = e.target.closest("[data-view-app]");
    if (app) return openTab({ id: `app:${app.dataset.viewApp}`, title: app.dataset.viewApp, app: app.dataset.viewApp });
  });
  $("#viewer").addEventListener("click", async (e) => {
    const v = S.viewer, tab = v.tabs.find((t) => t.id === v.active), hit = (name) => e.target.closest(`[${name}]`);
    if (hit("data-vw-close")) return closeTab(hit("data-vw-close").dataset.vwClose);
    if (hit("data-vw-tab")) { v.active = hit("data-vw-tab").dataset.vwTab; return renderViewer(); }
    if (hit("data-vw-closeall")) { v.tabs = []; return renderViewer(); }
    if (hit("data-vw-mode")) { tab.mode = hit("data-vw-mode").dataset.vwMode; return renderViewer(); }
    if (hit("data-vw-copy")) return navigator.clipboard.writeText(tab.data.text).then(() => toast("Copied", "ok"));
    if (hit("data-vw-open") || hit("data-vw-show")) {
      try { await api("/api/team/file/open", { body: { run: v.run, file: tab.file, show: !!hit("data-vw-show") } }); } catch (err) { toast(err.message, "error"); }
    }
  });
  // drag the edge to make the pane wider
  const grip = $("#viewerGrip"), width = (px) => { const w = Math.round(Math.max(340, Math.min(px, innerWidth * 0.7))); document.documentElement.style.setProperty("--viewer", `${w}px`); return w; };
  if (store.get("viewerWidth", 0)) width(store.get("viewerWidth", 0));
  grip.addEventListener("pointerdown", (e) => {
    grip.setPointerCapture(e.pointerId);
    const move = (m) => store.set("viewerWidth", width(innerWidth - m.clientX));
    grip.addEventListener("pointermove", move);
    grip.addEventListener("pointerup", () => grip.removeEventListener("pointermove", move), { once: true });
  });
  grip.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: 40, ArrowRight: -40 }[e.key];
    if (step) store.set("viewerWidth", width($("#viewer").offsetWidth + step));
  });
})();
