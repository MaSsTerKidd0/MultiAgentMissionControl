"use strict";
/* Mission Control — updates: tells about a newer version and installs it when the user clicks. Loaded after app.js. */

Object.assign(S, { update: null });

const updating = () => ["downloading", "installing"].includes(S.update?.step);
const megabytes = (n) => `${(n / 1e6).toFixed(1)} MB`;

let resultShown = false;
async function loadUpdate() {
  try {
    applyUpdate(await api("/api/update"));
    if (S.update.result && !resultShown) {
      resultShown = true;
      toast(S.update.result, S.update.result.startsWith("Updated") ? "ok" : "error");
    }
  } catch { /* an update is never worth an error message at the start */ }
}

/* ================= what's new, once after an update ================= */
async function whatsNew(asked) {
  try {
    const { current, new: unseen, releases } = await api("/api/whatsnew");
    if (!asked && (!unseen.length || !$("#modal").hidden)) return;
    const fresh = releases.filter((r) => asked ? r.version === current : unseen.includes(r.version));
    const older = releases.filter((r) => !fresh.includes(r));
    if (!fresh.length && !older.length) return;
    const notes = (r) => `<div class="md">${md(r.text)}</div>`;
    openModal(`<div class="modal wide wn" id="whatsNew" role="dialog" aria-label="What's new">
      <header><img src="/icon.svg" alt=""><div><h2>What's new in ${esc(fresh[0]?.version || current)}</h2><p>${fresh.length > 1 ? `You skipped a version, so here are the last ${fresh.length}.` : "Here is what changed."}</p></div></header>
      <div class="wn-body" tabindex="0">${fresh.map((r, i) => `${i ? `<h3 class="wn-version">${esc(r.version)}</h3>` : ""}${notes(r)}`).join("")}
        ${older.length ? `<details class="wn-older"><summary>Earlier versions</summary>${older.map((r) => `<h3 class="wn-version">${esc(r.version)}</h3>${notes(r)}`).join("")}</details>` : ""}</div>
      <footer>${fresh[0] ? `<a class="btn ghost" href="${esc(fresh[0].page)}" target="_blank" rel="noreferrer">Full release notes</a>` : ""}<span class="spacer"></span><button class="btn primary" data-close>Got it</button></footer></div>`);
    $("#whatsNew [data-close]").focus({ preventScroll: true });
    if (unseen.length) await api("/api/whatsnew/seen", { body: {} });
  } catch (e) { if (asked) toast(e.message, "error"); }
}

function applyUpdate(u) {
  S.update = u;
  renderUpdateButton();
  if ($("#updateModal")) renderUpdateModal();
  if (u.step === "installing") waitForNewVersion(u.found?.version);
  const box = $("#pfUpdate");
  if (box) box.innerHTML = updateCardHTML();
}

function renderUpdateButton() {
  const u = S.update, b = $("#updateBtn");
  b.hidden = !u?.found;
  if (!u?.found) return;
  const text = updating() ? "Updating…" : runActive() && u.installed ? "Update after this mission" : `Update to ${u.found.version}`;
  $("#updateText").textContent = text;
  b.title = text; // the collapsed sidebar shows only the icon
}

/* ================= the window with the notes ================= */
function openUpdate() {
  openModal(`<div class="modal wide" id="updateModal" role="dialog" aria-label="Update"></div>`);
  renderUpdateModal();
}

function renderUpdateModal() {
  const u = S.update, box = $("#updateModal");
  if (!u.found) { closeModal(); return; }
  const busy = runActive(), share = u.found.size ? Math.min(100, (u.done / u.found.size) * 100) : 0;
  const action = u.step === "installing" ? `<p class="up-state"><span class="spinner"></span>Installing. Mission Control closes for a moment and this window comes back by itself.</p>`
    : u.step === "downloading" ? `<p class="up-state"><span class="spinner"></span>Downloading… ${megabytes(u.done)} of ${megabytes(u.found.size)}</p><div class="progress"><i style="width:${share}%"></i></div>`
    : `${u.error ? `<p class="tr-error">${esc(u.error)}</p>` : ""}${u.installed && busy ? `<p class="up-state">A mission is running. You can update when it is finished.</p>` : ""}`;
  box.innerHTML = `
    <h2>Mission Control ${esc(u.found.version)}</h2>
    <p>You have ${esc(u.current)}. ${u.installed ? `The download is ${megabytes(u.found.size)}. Your notes and settings stay as they are.` : "This is a source copy, so get the new code yourself. Nothing is changed for you."}</p>
    <div class="up-notes md">${md(u.found.notes || "No release notes.")}</div>
    ${action}
    <footer><a class="btn ghost" href="${esc(u.found.page)}" target="_blank" rel="noreferrer">Release page</a><span class="spacer"></span>
      ${updating() ? "" : `<button class="btn ghost" data-close>Later</button>
      ${u.installed ? `<button class="btn primary" data-update-now ${busy ? "disabled" : ""}>${u.error ? "Try again" : "Update now"}</button>` : ""}`}</footer>`;
}

/* The old server is gone for some seconds. When the new one answers, the page loads again and is the new version. */
let waiting = false;
async function waitForNewVersion(version) {
  if (waiting) return;
  waiting = true;
  const before = await fetch("/api/hello").then((r) => r.json()).then((h) => h.pid).catch(() => 0);
  document.body.insertAdjacentHTML("beforeend", `<div class="up-cover" id="updateCover" role="status"><div><span class="spinner"></span><h2>Updating to ${esc(version)}</h2>
    <p>This window comes back by itself, usually in less than a minute.</p></div></div>`);
  const started = Date.now();
  const timer = setInterval(async () => {
    try {
      const hello = await fetch("/api/hello", { cache: "no-store" }).then((r) => r.json());
      if (hello.pid && hello.pid !== before) { clearInterval(timer); location.reload(); }
    } catch { /* still closed */ }
    if (Date.now() - started > 180000) {
      clearInterval(timer);
      $("#updateCover div").innerHTML = "<h2>This takes too long</h2><p>Close this window and open Mission Control from the Start menu. Your notes are safe.</p>";
    }
  }, 1000);
}

/* ================= Profile ================= */
function updateCardHTML() {
  const u = S.update;
  if (!u) return "";
  const state = u.step === "checking" ? "Checking…" : u.error ? u.error : u.found ? `Version ${u.found.version} is available.`
    : u.checked ? "You have the newest version." : "Not checked yet.";
  return `<h3>Updates</h3>
    <div class="pf-row"><span>Your version</span><b>${esc(u.current)}</b>${u.installed ? "" : `<span class="pf-hint">Source copy</span>`}<span class="spacer"></span>
      ${u.found ? `<button class="btn small primary" data-update-open>Update to ${esc(u.found.version)}</button>` : ""}
      <button class="btn small ghost" data-whats-new>What's new</button>
      <button class="btn small ghost" data-update-check ${u.step === "checking" || updating() ? "disabled" : ""}>Check for updates</button></div>
    <p class="pf-note" role="status">${esc(state)}</p>
    <label class="pick"><input type="checkbox" data-update-auto ${u.auto ? "checked" : ""}>Look for a new version once a day</label>
    <p class="pf-note">This only asks GitHub for the public list of versions. Nothing is installed until you click.</p>`;
}

(function wireUpdate() {
  $("#updateBtn").addEventListener("click", openUpdate);
  const post = async (path, body = {}) => { try { applyUpdate(await api(path, { body })); } catch (e) { toast(e.message, "error"); } };
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-update-now]")) post("/api/update/install");
    else if (e.target.closest("[data-update-open]")) openUpdate();
    else if (e.target.closest("[data-whats-new]")) whatsNew(true);
    else if (e.target.closest("[data-update-check]")) { S.update.step = "checking"; S.update.error = ""; applyUpdate(S.update); post("/api/update/check"); }
  });
  document.addEventListener("change", (e) => { if (e.target.matches("[data-update-auto]")) post("/api/update/auto", { on: e.target.checked }); });
  loadUpdate();
  setTimeout(() => whatsNew(false), 1200);  // after the first screen is there
})();
