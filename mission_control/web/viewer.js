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
  if ((runActive() && run.phase !== "review") || (!run.results?.length && !run.app_changes?.length)) return "";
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
  $("#viewerBody").innerHTML = tab.job ? browserTabHTML(tab) : tab.app ? appTabHTML(tab.app) : fileTabHTML(tab);
  $("#viewerTabs .on")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (tab.job) showFrame(tab, true);
}

/* ================= the team's browser ================= */
const viewOf = (job) => S.run?.views?.find((v) => v.job === job);
const hostOf = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; } };
const WEB_ICON = `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"/></svg>`;

/* the line on a job's card */
function browserRowHTML(j) {
  const v = viewOf(j.id), last = v?.steps[v.steps.length - 1];
  if (v) return `<button class="tr-web" data-view-web="${esc(j.id)}">${WEB_ICON}<span>${v.live ? `<i class="dot live"></i>` : ""}${esc(last?.what || "Browser")}${v.page.url ? ` · ${esc(hostOf(v.page.url))}` : ""}</span><b>${v.live ? "Watch" : `See ${v.steps.length} step${v.steps.length === 1 ? "" : "s"}`}</b></button>`;
  return j.pages?.length ? `<details class="tr-more"><summary>${j.pages.length} web page${j.pages.length === 1 ? "" : "s"} it opened</summary><ul class="tr-files">${j.pages.map((p) =>
    `<li><a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.title || p.url)}</a></li>`).join("")}</ul></details>` : "";
}

function browserTabHTML(tab) {
  const v = viewOf(tab.job);
  if (!v) return `<div class="empty">These pictures are only kept while Mission Control is open.</div>`;
  const step = v.steps.find((s) => s.n === tab.step), page = step || v.page;
  return `<div class="vw-head"><div><h2>${esc(step ? step.what : v.live ? `${workerInfo(v.worker).name} is browsing` : `What ${workerInfo(v.worker).name} looked at`)}</h2><p>${esc(v.title)}</p></div>
      <div class="vw-actions">${step && v.live ? `<button class="btn small ghost" data-web-live>Back to live</button>` : ""}${/^https?:/.test(page.url) ? `<a class="btn small ghost" href="${esc(page.url)}" target="_blank" rel="noopener noreferrer">Open in my browser</a>` : ""}</div></div>
    <div class="vw-scroll"><div class="vw-web"><div class="vw-address">${v.live && !step ? `<i class="dot live"></i>` : ""}<span>${esc(page.url || "No page opened yet")}</span></div>
      ${step && !step.seen ? `<div class="empty">${esc(workerInfo(v.worker).name)} did this with its own web search, so there is no picture.</div>` : `<img data-web-frame alt="${esc(page.title || "The page")}">`}</div>
      <ol class="vw-trail">${[...v.steps].reverse().map((s) => `<li><button data-web-step="${s.n}" class="${s.n === tab.step ? "on" : ""}"><time>${new Date(s.at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time><span>${esc(s.what)}</span></button></li>`).join("")}</ol></div>`;
}

/* puts the picture in place; while the page is live it is asked again a little later, only when this tab is open */
async function showFrame(tab, fresh) {
  clearTimeout(tab.timer);
  const image = $("#viewerBody [data-web-frame]"), v = viewOf(tab.job);
  if (!image || !v || S.viewer.tabs.find((t) => t.id === S.viewer.active) !== tab) return;
  if (tab.shown && fresh) image.src = tab.shown;  // no flicker while the new one is on its way
  try {
    const wanted = tab.step ? `step=${tab.step}` : `after=${fresh ? "" : tab.frame ?? ""}`;
    const answer = await fetch(`/api/browser/frame?run=${S.run.id}&job=${encodeURIComponent(tab.job)}&${wanted}`, { headers: { "X-Token": TOKEN } });
    if (answer.status === 200) {
      const url = URL.createObjectURL(await answer.blob()), old = tab.shown;
      tab.shown = url;
      const now = $("#viewerBody [data-web-frame]");
      if (now && S.viewer.active === tab.id) now.src = url;
      if (old) setTimeout(() => URL.revokeObjectURL(old), 1000);
    }
  } catch { /* the app is closing or busy; the next try shows it */ }
  if (v.live && !tab.step && !document.hidden) tab.timer = setTimeout(() => showFrame(tab), 600);
  else if (v.live && !tab.step) tab.timer = setTimeout(() => showFrame(tab), 3000);
}

const openWeb = (job) => openTab({ id: `web:${job}`, title: `Browser: ${workerInfo(viewOf(job)?.worker || "").name}`, job });

function onBrowserEvent(view) {
  S.run.views = [...(S.run.views || []).filter((v) => v.job !== view.job), view];
  const card = $(`#teamRun [data-job="${CSS.escape(view.job)}"]`), job = S.run.jobs?.find((j) => j.id === view.job);
  const row = card?.querySelector(".tr-web");
  if (row && job) row.outerHTML = browserRowHTML(job);
  else if (card) renderTeam();
  // the first time a mission opens a page the pane opens by itself; closed, it stays closed
  if (view.live && view.page.url && S.viewer.shownFor !== S.run.id && innerWidth > 1100) { S.viewer.shownFor = S.run.id; if (!S.viewer.tabs.length || S.viewer.run !== S.run.id) return openWeb(view.job); }
  const tab = S.viewer.tabs.find((t) => t.id === `web:${view.job}`);
  if (tab && S.viewer.active === tab.id && !tab.step) renderViewer();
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
    const web = e.target.closest("[data-view-web]");
    if (web) return openWeb(web.dataset.viewWeb);
    const app = e.target.closest("[data-view-app]");
    if (app) return openTab({ id: `app:${app.dataset.viewApp}`, title: app.dataset.viewApp, app: app.dataset.viewApp });
  });
  $("#viewer").addEventListener("click", async (e) => {
    const v = S.viewer, tab = v.tabs.find((t) => t.id === v.active), hit = (name) => e.target.closest(`[${name}]`);
    if (hit("data-vw-close")) return closeTab(hit("data-vw-close").dataset.vwClose);
    if (hit("data-vw-tab")) { v.active = hit("data-vw-tab").dataset.vwTab; return renderViewer(); }
    if (hit("data-vw-closeall")) { v.tabs = []; return renderViewer(); }
    if (hit("data-web-step")) { tab.step = Number(hit("data-web-step").dataset.webStep); return renderViewer(); }
    if (hit("data-web-live")) { tab.step = null; return renderViewer(); }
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
