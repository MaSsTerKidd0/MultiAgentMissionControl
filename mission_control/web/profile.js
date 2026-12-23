"use strict";
/* Mission Control — Profile: settings, account connections and each agent's models. Loaded after app.js and features.js. */

Object.assign(S, {
  profile: { tab: store.get("pfTab", "settings"), settings: null, conn: null, checking: false },
});

const initials = (name) => (name || "").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

function renderProfileButton() {
  const name = S.profile.settings?.profile?.name || "";
  $("#profileName").textContent = name || "Profile";
  const avatar = $("#profileAvatar");
  avatar.textContent = initials(name);
  avatar.classList.toggle("anon", !name);
}

async function loadProfile() {
  try {
    S.profile.settings = await api("/api/settings");
    renderProfileButton();
    renderProfile();
    if (S.profile.tab === "connections" && !S.profile.conn) loadConnections();
  } catch (e) { toast(e.message, "error"); }
}

async function loadConnections(refresh) {
  S.profile.checking = true;
  if (S.profile.tab === "connections") renderProfile();
  try {
    S.profile.conn = await api(`/api/connections${refresh ? "?refresh=1" : ""}`);
  } catch (e) { toast(e.message, "error"); }
  S.profile.checking = false;
  if (S.profile.tab === "connections") renderProfile();
}

function renderProfile() {
  $$("#profileTabs button").forEach((b) => b.classList.toggle("on", b.dataset.pfTab === S.profile.tab));
  const body = $("#profileBody");
  if (!S.profile.settings) { body.innerHTML = `<div class="empty"><span class="spinner"></span></div>`; return; }
  body.innerHTML = { settings: settingsHTML, connections: connectionsHTML, models: modelsHTML }[S.profile.tab]();
}

/* ================= Settings ================= */
function settingsHTML() {
  const p = S.profile.settings.profile;
  const o = S.runOpts;
  const theme = document.documentElement.dataset.theme;
  const found = S.agents.filter((a) => a.found);
  return `
    <section class="pf-card">
      <h3>You</h3>
      <div class="pf-me">
        <span class="me-avatar big ${p.name ? "" : "anon"}">${esc(initials(p.name))}</span>
        <label class="field grow"><span>Display name</span>
          <input id="pfName" value="${esc(p.name || "")}" maxlength="60" placeholder="Shown at the bottom of the sidebar"></label>
        <button class="btn primary" data-pf="save-name">Save</button>
      </div>
      <p class="pf-note">Stays on this PC. It isn't sent to the agents.</p>
    </section>

    <section class="pf-card">
      <h3>Appearance</h3>
      <div class="pf-row"><span>Theme</span>
        <div class="segmented">${["dark", "light"].map((t) => `<button data-pf-theme="${t}" class="${t === theme ? "on" : ""}">${t === "dark" ? "Dark" : "Light"}</button>`).join("")}</div>
      </div>
    </section>

    <section class="pf-card">
      <h3>New missions start with</h3>
      <div class="pf-row top"><span>Agents</span>
        <div class="pf-agent-picks">${S.agents.map((a) => `
          <button class="agent-toggle ${S.selected.has(a.id) ? "on" : ""} ${a.found ? "" : "missing"}" data-pf-agent="${a.id}" style="--agent:${a.color}" ${a.found ? "" : "disabled"}>
            <span class="mini">${esc(a.name[0])}</span>${esc(a.name)}</button>`).join("")}</div>
      </div>
      <div class="pf-row top"><span>Models</span>
        <div class="pf-model-grid">${found.map((a) => `
          <div class="pf-model-row" style="--agent:${a.color}"><span class="chip"><span class="mini">${esc(a.name[0])}</span>${esc(a.name)}</span>${modelSelect(a, null)}</div>`).join("")}</div>
      </div>
      <div class="pf-row"><span>Synthesizer</span>
        <label class="pick"><input type="checkbox" data-pf-opt="synth" ${o.synth ? "checked" : ""}>Merge the answers, written by</label>
        <select data-pf-opt="synthAgent">${found.map((a) => `<option value="${a.id}" ${a.id === o.synthAgent ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select>
      </div>
      <div class="pf-row"><span>Budget per agent</span>
        <span class="unit">$</span><input type="number" min="0.05" max="100" step="0.05" placeholder="none" data-pf-opt="budget" value="${esc(o.budget)}">
        <span class="pf-hint">Stops Claude Code at this cost. The others draw on plan limits.</span></div>
      <div class="pf-row"><span>Time limit</span>
        <input type="number" min="1" max="120" step="1" placeholder="10" data-pf-opt="minutes" value="${esc(o.minutes)}"><span class="unit">min</span>
        <span class="pf-hint">Stops any agent that runs longer.</span></div>
      <p class="pf-note">These are the same choices as on the Mission screen; change them in either place.</p>
    </section>

    <section class="pf-card">
      <h3>Storage</h3>
      <div class="pf-row"><span>Vault</span><code class="pf-path">${esc(S.vault || "")}</code>
        <button class="btn small ghost" data-pf="open-folder">Open folder</button>
        <button class="btn small ghost" data-pf="open-vault">Open in Obsidian</button></div>
      <p class="pf-note">Missions, projects, tasks and images are notes in the vault. </p>
      <div class="pf-row"><span>API keys</span><code class="pf-path" title="${esc(S.profile.settings.envFile)}">${esc(S.profile.settings.envFile)}</code>
        <button class="btn small ghost" data-pf="open-private">Open that folder</button></div>
      <p class="pf-note">You don't need any: each agent uses its own sign-in. To use a key instead, put it in this file, which stays on your PC. <code>.env.example</code> shows how.</p>
    </section>
    <p class="pf-note">Mission Control ${esc(S.profile.settings.version)}</p>`;
}

/* ================= Connections ================= */
function connectionsHTML() {
  const c = S.profile.conn;
  const head = `<div class="pf-toolbar"><span class="pf-note">${c ? `Checked ${Date.now() / 1000 - c.checked < 60 ? "just now" : esc(relTime(new Date(c.checked * 1000).toISOString()))}` : ""}</span>
    <span class="spacer"></span><button class="btn small ghost" data-pf="recheck" ${S.profile.checking ? "disabled" : ""}>
    ${S.profile.checking ? `<span class="spinner"></span> Checking…` : "Check again"}</button></div>`;
  if (!c) return head + `<div class="empty"><span class="spinner"></span> Asking each CLI who is signed in…</div>`;
  const g = c.git;
  return head + `
    <section class="pf-card">
      <h3>Agent accounts</h3>
      <p class="pf-note">Each agent uses its own CLI's sign-in. Mission Control only asks whether you're signed in; it never sees passwords or tokens.</p>
      <div class="pf-accounts">${c.accounts.map(accountHTML).join("")}</div>
    </section>

    <section class="pf-card">
      <h3>Git and GitHub</h3>
      ${g.installed ? `
        <div class="pf-kv"><span>Git</span><b>${esc(g.version)}</b></div>
        <div class="pf-kv"><span>Commits as</span><b>${g.name ? esc(g.name) : `<span class="warn">Not set</span>`}${g.email ? ` <span class="muted">· ${esc(g.email)}</span>` : ""}</b></div>
        <div class="pf-kv"><span>Push and pull sign-in</span><b>${g.credentials ? esc(g.credentials) : `<span class="warn">No credential helper</span>`}</b></div>
        <div class="pf-kv"><span>GitHub CLI</span><b>${g.gh ? "Installed · pull requests open from the app" : `<span class="muted">Not installed · pull requests open on github.com</span>`}</b></div>
        <footer><span class="spacer"></span><button class="btn small ghost" data-pf="git">Open Git</button></footer>`
      : `<div class="pf-none">Git isn't installed. Install Git for Windows to use the Git screen and Build missions.</div>`}
    </section>

    <section class="pf-card">
      <h3>MCP connectors</h3>
      <div class="pf-kv"><span>Found</span><b>${c.connectors.count} connector${c.connectors.count === 1 ? "" : "s"} · ${c.connectors.enabled} enabled</b></div>
      ${c.connectors.sources.length ? `<div class="pf-kv"><span>From</span><b>${c.connectors.sources.map((s) => `<span class="chip plain">${esc(s)}</span>`).join(" ")}</b></div>` : ""}
      <footer><span class="pf-note">Pick which ones agents may use for each mission.</span><span class="spacer"></span>
        <button class="btn small ghost" data-pf="connectors">Manage connectors</button></footer>
    </section>`;
}

function accountHTML(a) {
  const state = !a.installed ? ["missing", "Not installed"] : a.signedIn === true ? ["ok", "Signed in"]
    : a.signedIn === false ? ["off", "Signed out"] : ["unknown", "Unknown"];
  return `
    <article class="pf-account" style="--agent:${a.color}">
      <header><span class="avatar">${esc(a.name[0])}</span>
        <div><b>${esc(a.name)}</b><small>${esc(a.version || (a.installed ? "" : "CLI not found"))}</small></div>
        <span class="pf-state ${state[0]}"><i></i>${state[1]}</span></header>
      ${a.account ? `<div class="pf-account-id">${esc(a.account)}</div>` : ""}
      <div class="pf-account-detail">${esc(a.detail || "")}</div>
      <footer><code title="${esc(a.path)}">${esc(a.login)}</code><span class="spacer"></span>
        ${a.installed ? `<button class="btn small ${a.signedIn === true ? "ghost" : "primary"}" data-pf-signin="${a.id}"
          title="Opens a terminal running ${esc(a.login)}. Finish the sign-in in your browser, then press Check again.">
          ${a.signedIn === true ? "Switch account" : "Sign in"}</button>` : ""}</footer>
    </article>`;
}

/* ================= Models ================= */
function modelsHTML() {
  const custom = S.profile.settings.models || {};
  return `<p class="pf-note pf-lead">Each agent's list comes from its CLI. Add a model the CLI accepts but doesn't list — a new release, a preview, or one your plan unlocks. It then shows in the model menus on the Mission screen.</p>` +
    S.agents.map((a) => {
      const mine = custom[a.id] || [];
      const builtIn = (a.models || []).filter((m) => !m.custom);
      const current = modelOf(a.id);
      const row = (m, isCustom) => `
        <div class="pf-model ${current === m.id ? "current" : ""}">
          <div><b>${esc(m.label)}</b>${m.label !== m.id ? `<code>${esc(m.id)}</code>` : ""}</div>
          ${isCustom ? `<span class="chip mc">Added by you</span>` : ""}
          ${m.id === a.defaultModel ? `<span class="chip plain">CLI default</span>` : ""}
          <span class="spacer"></span>
          ${current === m.id ? `<span class="pf-current">Used for new missions</span>`
            : `<button class="btn small ghost" data-pf-use="${a.id}" data-model-id="${esc(m.id)}" ${a.found ? "" : "disabled"}>Use for new missions</button>`}
          ${isCustom ? `<button class="icon-btn" data-pf-remove="${a.id}" data-model-id="${esc(m.id)}" title="Remove ${esc(m.id)}">${ICON.x}</button>` : ""}
        </div>`;
      return `
        <section class="pf-card pf-agent-models" style="--agent:${a.color}">
          <h3><span class="avatar sm">${esc(a.name[0])}</span>${esc(a.name)}
            <span class="muted">${builtIn.length} from the CLI${mine.length ? ` · ${mine.length} added` : ""}</span>
            ${current ? `<span class="spacer"></span><button class="btn small ghost" data-pf-use="${a.id}" data-model-id="">Back to the CLI default</button>` : ""}</h3>
          ${a.found ? "" : `<div class="pf-none">The ${esc(a.command)} CLI isn't installed, so its models can't be listed.</div>`}
          <div class="pf-model-list">
            ${mine.map((m) => row(m, true)).join("")}
            ${builtIn.map((m) => row(m, false)).join("")}
          </div>
          <form class="pf-add" data-pf-add="${a.id}">
            <input name="id" placeholder="Model id, as the CLI's --model takes it" required maxlength="80" autocomplete="off" spellcheck="false">
            <input name="label" placeholder="Name to show (optional)" maxlength="60">
            <button class="btn small primary" ${a.found ? "" : "disabled"}>Add model</button>
          </form>
        </section>`;
    }).join("");
}

/* ================= actions ================= */
function setAgentModel(id, field, value) {
  const entry = (S.models[id] = S.models[id] || {});
  entry[field] = value;
  if (field === "model") {
    const a = agentById(id);
    const model = a?.models?.find((x) => x.id === (value || a.defaultModel));
    if (entry.effort && !(model?.efforts || []).includes(entry.effort)) entry.effort = "";
  }
  store.set("models", S.models);
  if (!runActive()) renderLanes();
}

(function wireProfile() {
  $("#profileBtn").addEventListener("click", () => setView("profile"));
  $("#profileTabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pf-tab]");
    if (!b) return;
    S.profile.tab = b.dataset.pfTab;
    store.set("pfTab", S.profile.tab);
    renderProfile();
    if (S.profile.tab === "connections" && !S.profile.conn && !S.profile.checking) loadConnections();
  });
  const body = $("#profileBody");
  body.addEventListener("click", async (e) => {
    const t = e.target;
    const theme = t.closest("[data-pf-theme]");
    if (theme) {
      if (document.documentElement.dataset.theme !== theme.dataset.pfTheme) $("#themeToggle").click();
      return renderProfile();
    }
    const ag = t.closest("[data-pf-agent]");
    if (ag) {
      const id = ag.dataset.pfAgent;
      S.selected.has(id) ? S.selected.delete(id) : S.selected.add(id);
      store.set("selected", [...S.selected]);
      renderToggles();
      if (!runActive()) renderLanes();
      return renderProfile();
    }
    const signin = t.closest("[data-pf-signin]");
    if (signin) {
      try {
        await api("/api/connections/sign-in", { body: { agent: signin.dataset.pfSignin } });
        toast("A terminal opened for the sign-in. Finish it in your browser, then press Check again.", "ok");
      } catch (err) { toast(err.message, "error"); }
      return;
    }
    const use = t.closest("[data-pf-use]");
    if (use) { setAgentModel(use.dataset.pfUse, "model", use.dataset.modelId); return renderProfile(); }
    const rm = t.closest("[data-pf-remove]");
    if (rm) {
      try {
        S.profile.settings = await api("/api/settings/models/remove", { body: { agent: rm.dataset.pfRemove, id: rm.dataset.modelId } });
        if (modelOf(rm.dataset.pfRemove) === rm.dataset.modelId) setAgentModel(rm.dataset.pfRemove, "model", "");
        await waitForAgents();
        renderProfile();
        toast(`Removed ${rm.dataset.modelId}`, "ok");
      } catch (err) { toast(err.message, "error"); }
      return;
    }
    const b = t.closest("[data-pf]");
    if (!b) return;
    switch (b.dataset.pf) {
      case "save-name":
        try {
          S.profile.settings = await api("/api/settings", { method: "PATCH", body: { profile: { name: $("#pfName").value } } });
          renderProfileButton(); renderProfile(); toast("Saved", "ok");
        } catch (err) { toast(err.message, "error"); }
        return;
      case "recheck": return loadConnections(true);
      case "git": return setView("git");
      case "connectors": return setView("connectors");
      case "open-folder": return $("#openFolder").click();
      case "open-private": return api("/api/open", { body: { target: "private" } }).catch((err) => toast(err.message, "error"));
      case "open-vault": return $("#openVault").click();
    }
  });
  body.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.id === "pfName") { e.preventDefault(); body.querySelector("[data-pf=save-name]").click(); }
  });
  body.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches("[data-model]")) return setAgentModel(t.dataset.model, "model", t.value), renderProfile();
    if (t.matches("[data-effort]")) return setAgentModel(t.dataset.effort, "effort", t.value);
    if (t.matches("[data-pf-opt]")) {
      S.runOpts[t.dataset.pfOpt] = t.type === "checkbox" ? t.checked : t.value;
      store.set("runOpts", S.runOpts);
      renderOptsPill();
    }
  });
  body.addEventListener("submit", async (e) => {
    const form = e.target.closest("[data-pf-add]");
    if (!form) return;
    e.preventDefault();
    const agent = form.dataset.pfAdd;
    try {
      S.profile.settings = await api("/api/settings/models", { body: { agent, id: form.id.value.trim(), label: form.label.value.trim() } });
      await waitForAgents();
      renderProfile();
      toast(`Added ${form.id.value.trim()} to ${agentById(agent)?.name}`, "ok");
    } catch (err) { toast(err.message, "error"); }
  });

  // The server re-reads the agents after a model change and pushes them as an "agents" event; wait for it briefly.
  async function waitForAgents() {
    try { S.agents = (await api("/api/state")).agents; renderToggles(); if (!runActive()) renderLanes(); } catch { /* the event will follow */ }
  }

  api("/api/settings").then((s) => { S.profile.settings = s; renderProfileButton(); }).catch(() => {});
  if ($("#view-profile").classList.contains("active")) loadProfile();
})();
