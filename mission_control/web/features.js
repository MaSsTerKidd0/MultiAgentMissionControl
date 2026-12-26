"use strict";
/* Mission Control — Git, build missions, synthesis, images, usage & plan limits. Loaded after app.js. */

const SERIES = [ // fixed categorical order, validated for dark and light surfaces
  { id: "codex", name: "Codex", color: "#10a37f" },
  { id: "claude", name: "Claude Code", color: "#d97757" },
  { id: "antigravity", name: "Antigravity", color: "#4c8df6" },
  { id: "copilot", name: "GitHub Copilot", color: "#c2549d" },
  { id: "synthesis", name: "Synthesis", color: "#a8841a" },
];
const ASPECT_LABELS = { square: "1:1", landscape: "16:9", portrait: "9:16", photo: "4:3", tall: "3:4" };
const BRANCH_ICON = '<svg viewBox="0 0 24 24"><circle cx="6" cy="5" r="2.2"/><circle cx="6" cy="19" r="2.2"/><circle cx="18" cy="8" r="2.2"/><path d="M6 7.2v9.6M18 10.2c0 4-6 3-11 6.5"/></svg>';

Object.assign(S, {
  repos: [], gh: false,
  repoSel: store.get("repoSel", ""),
  runOpts: store.get("runOpts", { synth: false, synthAgent: "claude", budget: "", minutes: "" }),
  git: { repo: store.get("gitRepo", ""), tab: "changes", data: null, sel: null, diff: "" },
  img: { gallery: [], job: null, refs: [], aspect: store.get("imgAspect", "square") },
  quota: null, history: [], usageN: store.get("usageN", 30), usageTable: false,
});

const q = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
const gitApi = (action, extra = {}) => api("/api/git/action", { body: { repo: S.git.repo, action, ...extra } });
const relTime = (iso) => {
  if (!iso) return "";
  const ms = new Date(iso) - Date.now();
  const abs = Math.abs(ms) / 60000;
  const txt = abs < 60 ? `${Math.round(abs)}m` : abs < 2880 ? `${Math.round(abs / 60)}h` : `${Math.round(abs / 1440)}d`;
  return ms >= 0 ? `in ${txt}` : `${txt} ago`;
};

/* ================= run options: build repo, synthesizer, budget, time ================= */
function runExtras() {
  const o = S.runOpts;
  return {
    project: S.projectSel || null,
    repo: S.repoSel || null,
    synth: o.synth ? { agent: o.synthAgent || "claude", model: modelOf(o.synthAgent || "claude") } : null,
    budget: o.budget ? Number(o.budget) : null,
    minutes: o.minutes ? Number(o.minutes) : null,
  };
}

function renderRepoSelect() {
  const sel = $("#repoSelect");
  if (!S.repos.some((r) => r.path === S.repoSel)) S.repoSel = "";
  sel.innerHTML = `<option value="">Advise · no file edits</option>` +
    S.repos.map((r) => `<option value="${esc(r.path)}" ${r.path === S.repoSel ? "selected" : ""}>Build in ${esc(r.name)}</option>`).join("");
  $("#modePill").classList.toggle("active", !!S.repoSel);
}

function renderOptsPill() {
  const o = S.runOpts;
  const bits = [o.synth && "Synthesize", o.budget && `$${o.budget}`, o.minutes && `${o.minutes}m`].filter(Boolean);
  $("#optsPillText").textContent = bits.length ? bits.join(" · ") : "Options";
  $("#optsPill").classList.toggle("active", bits.length > 0);
}

function renderOptsPopover() {
  const o = S.runOpts;
  $("#optsPopover").innerHTML = `
    <h4>Synthesizer</h4>
    <label class="pick"><input type="checkbox" data-opt="synth" ${o.synth ? "checked" : ""}>Merge the answers when all agents finish</label>
    <div class="field-inline"><span>Written by</span><select data-opt="synthAgent">${S.agents.filter((a) => a.found)
      .map((a) => `<option value="${a.id}" ${a.id === o.synthAgent ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></div>
    <h4>Limits per agent</h4>
    <div class="field-inline"><span>Budget</span><span class="unit">$</span><input type="number" min="0.05" max="100" step="0.05" placeholder="none" data-opt="budget" value="${esc(o.budget)}"></div>
    <div class="field-inline"><span>Time limit</span><input type="number" min="1" max="120" step="1" placeholder="10" data-opt="minutes" value="${esc(o.minutes)}"><span class="unit">min</span></div>
    <div class="note">The budget stops Claude Code when it reaches it; Codex and Antigravity don't report a price — they draw on your plan limits, shown on the Usage page. The time limit stops any agent.</div>`;
}

/* ================= synthesis ================= */
function renderSynthesis() {
  const s = S.run?.synthesis;
  const box = $("#synthesis");
  if (!s) { box.innerHTML = ""; return; }
  const live = isLive(s.status);
  const a = agentById(s.agent);
  box.innerHTML = `
    <article class="lane synth" style="--agent:${SERIES.find((x) => x.id === "synthesis").color}">
      <header>
        <span class="avatar">Σ</span>
        <div class="lane-title"><b>Synthesis</b><small>Merged by ${esc(a?.name || s.agent)}${s.model ? ` · ${esc(s.model)}` : ""}</small></div>
        <span class="status ${statusClass(s.status)}"><i></i>${esc(s.status)}</span>
      </header>
      <div class="lane-body">${s.output ? `<div class="md output">${md(s.output)}${live ? '<span class="caret"></span>' : ""}</div>`
        : `<div class="lane-empty"><div><div class="ring"></div>Reading every answer…</div></div>`}</div>
      <footer><span>${usageHTML(s.usage)}</span><span class="spacer"></span>
        <button class="btn small ghost" data-copy-synth ${s.output ? "" : "disabled"}>${ICON.copy}Copy</button></footer>
    </article>`;
}

let synthTimer = null;
function onSynthesisEvent(ev) {
  const s = S.run.synthesis;
  if (!s) return refreshSoon();
  if (ev.kind === "delta") s.output += ev.text;
  else if (ev.kind === "usage") s.usage = ev.usage;
  else if (ev.kind === "status") Object.assign(s, ev.lane);
  else if (ev.kind === "activity") s.activity.push(ev.text);
  if (ev.kind === "status") { renderSynthesis(); renderRunbar(); return; }
  if (!synthTimer) synthTimer = setTimeout(() => { synthTimer = null; renderSynthesis(); renderRunbar(); }, 80);
}

/* ================= build lanes: worktree actions ================= */
function worktreeHTML(a, lane) {
  const wt = lane.worktree;
  if (wt.removed) return `<div class="wt muted">${BRANCH_ICON}<span>Branch <code>${esc(wt.branch)}</code> discarded</span></div>`;
  if (!lane.ended) return `<div class="wt">${BRANCH_ICON}<code>${esc(wt.branch)}</code><span class="muted">editing its own copy…</span></div>`;
  const changed = wt.files > 0;
  return `<div class="wt">${BRANCH_ICON}<code title="${esc(wt.path)}">${esc(wt.branch)}</code>
    ${changed ? `<span class="stat">${wt.files} file${wt.files === 1 ? "" : "s"} <b class="add">+${wt.insertions}</b> <b class="del">−${wt.deletions}</b></span>` : `<span class="muted">no file changes</span>`}
    <span class="spacer"></span>
    ${changed ? `<button class="btn small ghost" data-wt="diff" data-agent="${a.id}">Diff</button>
      <button class="btn small ghost" data-wt="editor" data-agent="${a.id}">VS Code</button>
      <button class="btn small ghost" data-wt="merge" data-agent="${a.id}">Merge</button>
      <button class="btn small ghost" data-wt="pr" data-agent="${a.id}">Open PR</button>` : ""}
    <button class="btn small ghost danger" data-wt="discard" data-agent="${a.id}" title="Delete this worktree and its branch">${ICON.trash}</button></div>`;
}

async function worktreeAction(kind, agentId) {
  const lane = S.run?.lanes?.[agentId];
  const wt = lane?.worktree;
  const repo = S.run?.repo;
  if (!wt || !repo) return;
  const name = agentById(agentId)?.name || agentId;
  const call = (action, extra) => api("/api/git/action", { body: { repo, action, ...extra } });
  try {
    if (kind === "diff") {
      const { diff } = await api(`/api/git/diff?${q({ repo, base: wt.base, branch: wt.branch, t: "" })}`);
      openModal(`<div class="modal xl"><h2>${esc(name)} · <code>${esc(wt.branch)}</code></h2>
        <div class="diff-box">${diffHTML(diff)}</div><footer><button class="btn" data-close>Close</button></footer></div>`);
    } else if (kind === "editor") {
      await call("editor", { path: wt.path });
    } else if (kind === "merge") {
      if (!confirm(`Merge ${name}'s branch ${wt.branch} into the branch currently checked out in ${repo}?\n\nThe repository must have no uncommitted changes.`)) return;
      const res = await call("merge", { branch: wt.branch, message: `Merge ${name}'s changes (${wt.branch})` });
      toast(res.output?.split("\n")[0] || "Merged", "ok");
      if (S.git.repo === repo) refreshGit();
    } else if (kind === "pr") {
      if (!confirm(`Push ${wt.branch} to GitHub (origin) and open a pull request into ${wt.baseBranch}?`)) return;
      const res = await call("pr", { branch: wt.branch, base: wt.baseBranch, title: `${name}: ${S.run.mission.split("\n")[0].slice(0, 70)}`,
        body: `${lane.output}\n\n---\nMission Control run ${S.run.id}` });
      toast(res.via === "gh" ? "Pull request created" : "Branch pushed — finish the pull request on GitHub", "ok");
    } else if (kind === "discard") {
      if (!confirm(`Delete ${name}'s worktree and the branch ${wt.branch}? Its changes will be lost.`)) return;
      await call("remove-worktree", { path: wt.path, branch: wt.branch });
      wt.removed = true;
      renderLane(agentId);
      toast("Worktree removed", "ok");
    }
  } catch (e) { toast(e.message, "error"); }
}

async function compareDiffs() {
  const run = S.run;
  const lanes = Object.entries(run?.lanes || {}).filter(([, l]) => l.worktree && !l.worktree.removed);
  if (!lanes.length) return;
  openModal(`<div class="modal xl"><h2>Compare the agents' changes</h2><div class="compare" id="compare">${lanes.map(([id]) =>
    `<section><header style="--agent:${agentById(id)?.color}"><span class="avatar">${esc(agentById(id)?.name[0] || "?")}</span>${esc(agentById(id)?.name || id)}</header><div class="diff-box"><div class="spinner"></div></div></section>`).join("")}</div>
    <footer><button class="btn" data-close>Close</button></footer></div>`);
  const sections = $$("#compare section");
  await Promise.all(lanes.map(async ([id, l], i) => {
    const box = sections[i].querySelector(".diff-box");
    const head = sections[i].querySelector("header");
    head.insertAdjacentHTML("beforeend", `<span class="stat">${l.worktree.files} files <b class="add">+${l.worktree.insertions}</b> <b class="del">−${l.worktree.deletions}</b></span>`);
    try {
      const { diff } = await api(`/api/git/diff?${q({ repo: run.repo, base: l.worktree.base, branch: l.worktree.branch })}`);
      box.innerHTML = diffHTML(diff);
    } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  }));
}

/* ================= diff rendering ================= */
function diffHTML(text) {
  if (!text || !text.trim()) return `<div class="empty">No differences.</div>`;
  const lines = text.split("\n");
  const out = [];
  let a = 0, b = 0;
  for (const [i, line] of lines.entries()) {
    if (i > 8000) { out.push(`<div class="dl meta"><span class="code">… ${lines.length - i} more lines</span></div>`); break; }
    if (line.startsWith("diff --git")) {
      const m = line.match(/ b\/(.+)$/);
      out.push(`<div class="dfile">${esc(m ? m[1] : line)}</div>`);
    } else if (line.startsWith("@@")) {
      const m = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)/);
      if (m) { a = +m[1]; b = +m[2]; }
      out.push(`<div class="dl hunk"><span class="ln"></span><span class="ln"></span><span class="code">${esc(line)}</span></div>`);
    } else if (/^(index |--- |\+\+\+ |new file|deleted file|similarity|rename |old mode|new mode|Binary)/.test(line)) {
      if (line.startsWith("Binary") || line.startsWith("new file") || line.startsWith("deleted file") || line.startsWith("rename "))
        out.push(`<div class="dl meta"><span class="ln"></span><span class="ln"></span><span class="code">${esc(line)}</span></div>`);
    } else if (line.startsWith("+")) {
      out.push(`<div class="dl add"><span class="ln"></span><span class="ln">${b++}</span><span class="code">${esc(line)}</span></div>`);
    } else if (line.startsWith("-")) {
      out.push(`<div class="dl del"><span class="ln">${a++}</span><span class="ln"></span><span class="code">${esc(line)}</span></div>`);
    } else if (line.startsWith(" ")) {
      out.push(`<div class="dl"><span class="ln">${a++}</span><span class="ln">${b++}</span><span class="code">${esc(line)}</span></div>`);
    } else if (line.trim()) {
      out.push(`<div class="dl meta"><span class="ln"></span><span class="ln"></span><span class="code">${esc(line)}</span></div>`);
    }
  }
  return `<div class="diff">${out.join("")}</div>`;
}

/* ================= Git view ================= */
async function loadRepos() {
  try {
    const res = await api("/api/git/repos");
    S.repos = res.repos;
    S.gh = res.gh;
    renderRepoSelect();
    renderRepoList();
    if (!S.repos.some((r) => r.path === S.git.repo)) S.git.repo = S.repos[0]?.path || "";
    if (S.git.repo && $("#view-git").classList.contains("active")) refreshGit();
    else if (!S.git.repo) $("#gitMain").innerHTML = emptyGitHTML();
  } catch (e) { toast(e.message, "error"); }
}

function emptyGitHTML() {
  return `<div class="git-empty"><div>${BRANCH_ICON}</div><h2>No repositories yet</h2>
    <p>Add a project folder that uses Git. You'll see its changes, history and branches here, and you can run build missions in it.</p>
    <button class="btn primary" data-add-repo>Add repository</button></div>`;
}

function renderRepoList() {
  $("#repoList").innerHTML = S.repos.map((r) => `
    <button class="repo ${r.path === S.git.repo ? "active" : ""}" data-repo="${esc(r.path)}" title="${esc(r.path)}">
      ${BRANCH_ICON}<div><b>${esc(r.name)}</b><small>${esc(r.path.replace(/^C:\\Users\\[^\\]+\\/i, "~\\"))}</small></div>
      <span class="x" data-remove-repo="${esc(r.path)}" title="Remove from list (keeps the folder)">${ICON.x}</span></button>`).join("")
    || `<div class="muted small-note">No repositories added.</div>`;
}

async function selectRepo(path) {
  S.git.repo = path;
  S.git.sel = null;
  S.git.diff = "";
  store.set("gitRepo", path);
  renderRepoList();
  refreshGit();
}

async function refreshGit() {
  if (!S.git.repo) return;
  if (!S.git.data || S.git.data.path !== S.git.repo) $("#gitMain").innerHTML = `<div class="empty"><span class="spinner"></span> Reading repository…</div>`;
  try {
    S.git.data = await api(`/api/git/status?${q({ repo: S.git.repo })}`);
    $("#gitCount").textContent = S.git.data.files.length || "";
    renderGit();
  } catch (e) {
    $("#gitMain").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function fileRow(f, staged) {
  const code = staged ? f.index : f.untracked ? "U" : f.work;
  const key = `${staged ? "s" : "w"}:${f.path}`;
  const active = S.git.sel?.key === key;
  return `<div class="gfile ${active ? "active" : ""}" data-file="${esc(f.path)}" data-staged="${staged ? 1 : 0}" data-untracked="${f.untracked ? 1 : 0}" title="${esc(f.orig ? `${f.orig} → ${f.path}` : f.path)}">
    <span class="code-${esc(code)}">${esc(code)}</span><span class="path">${esc(f.path)}</span>
    ${staged ? `<button class="icon-btn" data-git="unstage" title="Unstage">−</button>`
      : `<button class="icon-btn" data-git="discard" title="Discard changes">${ICON.trash}</button><button class="icon-btn" data-git="stage" title="Stage">+</button>`}</div>`;
}

function renderGit() {
  const d = S.git.data;
  if (!d) return;
  const staged = d.files.filter((f) => f.staged);
  const work = d.files.filter((f) => f.unstaged);
  const tab = S.git.tab;
  const tabs = [["changes", `Changes${d.files.length ? ` <span class="nav-count">${d.files.length}</span>` : ""}`], ["history", "History"], ["branches", `Branches <span class="nav-count">${d.branches.length}</span>`]];
  let body = "";
  if (tab === "changes") {
    body = `<div class="git-split">
      <div class="git-files">
        ${d.clean ? `<div class="empty">${ICON.check} Working tree clean</div>` : ""}
        ${staged.length ? `<div class="ghead">Staged <span class="spacer"></span><button class="link" data-git-all="unstage">Unstage all</button></div>${staged.map((f) => fileRow(f, true)).join("")}` : ""}
        ${work.length ? `<div class="ghead">Changes <span class="spacer"></span><button class="link" data-git-all="stage">Stage all</button></div>${work.map((f) => fileRow(f, false)).join("")}` : ""}
        <div class="commit-box">
          <textarea id="commitMsg" rows="3" placeholder="Commit message">${esc(S.git.msg || "")}</textarea>
          <div class="row"><button class="btn primary small" data-commit="1" ${d.clean ? "disabled" : ""}>${staged.length ? "Commit" : "Commit all"}</button>
          <button class="btn ghost small" data-commit="push" ${d.clean ? "disabled" : ""}>Commit &amp; push</button></div>
        </div>
      </div>
      <div class="diff-box" id="gitDiff">${S.git.sel ? diffHTML(S.git.diff) : `<div class="empty">Select a file to see its changes.</div>`}</div>
    </div>`;
  } else if (tab === "history") {
    body = `<div class="git-split">
      <div class="git-files">${d.log.map((c) => `<div class="gcommit ${S.git.sel?.sha === c.sha ? "active" : ""}" data-sha="${esc(c.sha)}">
        <b>${esc(c.subject)}</b><small><code>${esc(c.short)}</code> · ${esc(c.author)} · ${esc(c.when)}</small>
        ${c.refs ? `<div class="refs">${c.refs.split(", ").filter(Boolean).map((r) => `<span class="chip plain">${esc(r.replace("HEAD -> ", "⦿ "))}</span>`).join("")}</div>` : ""}</div>`).join("") || `<div class="empty">No commits yet.</div>`}</div>
      <div class="diff-box" id="gitDiff">${S.git.sel?.sha ? diffHTML(S.git.diff) : `<div class="empty">Select a commit.</div>`}</div></div>`;
  } else {
    const wts = new Map(d.worktrees.map((w) => [w.branch, w]));
    body = `<div class="branches">${d.branches.map((b) => {
      const wt = wts.get(b.name);
      const mc = b.name.startsWith("mc/");
      return `<div class="branch ${b.current ? "current" : ""}">
        ${BRANCH_ICON}<div><b>${esc(b.name)}</b>${b.current ? ` <span class="chip plain">current</span>` : ""}${mc ? ` <span class="chip mc">agent</span>` : ""}
        <small>${esc(b.sha)} · ${esc(b.when)}${b.upstream ? ` · ↔ ${esc(b.upstream)}` : ""}${wt && !b.current ? ` · worktree ${esc(wt.path)}` : ""}</small></div>
        <span class="spacer"></span>
        ${!b.current ? `<button class="btn small ghost" data-branch-act="compare" data-branch="${esc(b.name)}">Compare</button>
          <button class="btn small ghost" data-branch-act="merge" data-branch="${esc(b.name)}">Merge into ${esc(d.branch)}</button>` : ""}
        ${!b.current && !wt ? `<button class="btn small ghost" data-branch-act="switch" data-branch="${esc(b.name)}">Switch</button>` : ""}
        ${d.github ? `<button class="btn small ghost" data-branch-act="pr" data-branch="${esc(b.name)}">PR</button>` : ""}
        ${mc && wt ? `<button class="btn small ghost" data-branch-act="editor" data-path="${esc(wt.path)}">VS Code</button>
          <button class="btn small ghost danger" data-branch-act="remove" data-branch="${esc(b.name)}" data-path="${esc(wt.path)}" title="Delete the worktree and branch">${ICON.trash}</button>` : ""}
      </div>`;
    }).join("")}
    <button class="btn ghost small" data-branch-act="new">+ New branch from ${esc(d.branch)}</button></div>`;
  }
  $("#gitMain").innerHTML = `
    <div class="git-head">
      <div class="title"><h2>${esc(d.name)}</h2><span class="chip">${BRANCH_ICON}${esc(d.branch)}</span>
        ${d.upstream ? `<span class="chip plain" title="Compared with ${esc(d.upstream)}">↑${d.ahead} ↓${d.behind}</span>` : `<span class="chip plain">no upstream</span>`}</div>
      <div class="head-actions">
        <button class="btn small ghost" data-git-top="refresh" title="Refresh">⟳</button>
        <button class="btn small ghost" data-git-top="fetch">Fetch</button>
        <button class="btn small ghost" data-git-top="pull" ${d.upstream ? "" : "disabled"}>Pull</button>
        <button class="btn small ghost" data-git-top="push" ${Object.keys(d.remotes).length ? "" : "disabled"}>Push${d.ahead ? ` ${d.ahead}` : ""}</button>
        <button class="btn small ghost" data-git-top="editor">VS Code</button>
        <button class="btn small ghost" data-git-top="folder">Folder</button>
        ${d.github ? `<button class="btn small ghost" data-git-top="github">${ICON.ext}GitHub</button><button class="btn small ghost" data-git-top="issue">New issue</button>` : ""}
      </div>
    </div>
    <div class="tabs">${tabs.map(([id, label]) => `<button class="${id === tab ? "on" : ""}" data-git-tab="${id}">${label}</button>`).join("")}</div>
    ${body}`;
}

async function showFileDiff(path, staged, untracked) {
  S.git.sel = { key: `${staged ? "s" : "w"}:${path}`, path, staged, untracked };
  S.git.diff = "";
  renderGit();
  try {
    S.git.diff = (await api(`/api/git/diff?${q({ repo: S.git.repo, path, staged: staged ? 1 : 0, untracked: untracked ? 1 : 0 })}`)).diff;
  } catch (e) { S.git.diff = ""; toast(e.message, "error"); }
  renderGit();
}

async function showCommit(sha) {
  S.git.sel = { sha };
  S.git.diff = "";
  renderGit();
  try { S.git.diff = (await api(`/api/git/diff?${q({ repo: S.git.repo, sha })}`)).diff; }
  catch (e) { toast(e.message, "error"); }
  renderGit();
}

async function gitDo(label, fn) {
  try {
    const res = await fn();
    if (label) toast(typeof label === "function" ? label(res) : label, "ok");
    await refreshGit();
    return res;
  } catch (e) { toast(e.message, "error"); }
}

function addRepoModal() {
  openModal(`
    <form class="modal wide" id="repoForm">
      <h2>Add a repository</h2>
      <p>Paste the folder of a project that uses Git, or pick one found on this PC.</p>
      <div class="field"><label>Folder</label><input name="path" placeholder="C:\\Users\\…\\Projects\\my-app" required></div>
      <div class="found" id="foundRepos"><div class="muted"><span class="spinner"></span> Looking in Desktop, Documents and source folders…</div></div>
      <footer><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary">Add</button></footer>
    </form>`);
  const form = $("#repoForm");
  form.path.focus();
  const add = async (path) => {
    try {
      S.repos = (await api("/api/git/repos", { body: { path } })).repos;
      closeModal();
      toast(`Added ${S.repos[0].name}`, "ok");
      S.git.repo = S.repos[0].path;
      store.set("gitRepo", S.git.repo);
      renderRepoSelect(); renderRepoList(); refreshGit();
    } catch (e) { toast(e.message, "error"); }
  };
  form.addEventListener("submit", (e) => { e.preventDefault(); add(form.path.value.trim()); });
  form.addEventListener("click", (e) => { const b = e.target.closest("[data-found]"); if (b) add(b.dataset.found); });
  api("/api/git/discover").then(({ found }) => {
    const box = $("#foundRepos");
    if (!box) return;
    box.innerHTML = found.length ? `<label>Found on this PC</label>` + found.map((p) => `<button type="button" class="found-repo" data-found="${esc(p)}">${BRANCH_ICON}<span><b>${esc(p.split("\\").pop())}</b><small>${esc(p)}</small></span><span class="spacer"></span>Add</button>`).join("")
      : `<div class="muted">No other repositories found in the usual folders.</div>`;
  }).catch(() => {});
}

/* ================= Images ================= */
async function loadImages() {
  try {
    const res = await api("/api/images");
    S.img.gallery = res.gallery;
    if (res.job) S.img.job = res.job;
    renderAspect(); renderImageJob(); renderGallery();
  } catch (e) { toast(e.message, "error"); }
}

function renderAspect() {
  $("#aspectSeg").innerHTML = Object.entries(ASPECT_LABELS).map(([k, label]) =>
    `<button class="${k === S.img.aspect ? "on" : ""}" data-aspect="${k}" title="${k}">${label}</button>`).join("");
}

function renderImageRefs() {
  $("#imageRefs").innerHTML = S.img.refs.map((p) => `
    <div class="thumb ${p.loading ? "loading" : ""}" title="${esc(p.name)}"><img src="${p.url}" alt="">
    <span class="name">${esc(p.name)}</span><button class="x" data-remove-ref="${p.key}" title="Remove">${ICON.x}</button></div>`).join("");
}

async function addImageRefs(fileList) {
  for (const file of [...fileList]) {
    if (!file.type.startsWith("image/")) continue;
    const ref = { key: Math.random().toString(36).slice(2), name: file.name || "reference.png", url: URL.createObjectURL(file), loading: true };
    S.img.refs.push(ref);
    renderImageRefs();
    try {
      ref.id = (await api("/api/photos", { body: file, headers: { "X-Filename": encodeURIComponent(ref.name), "Content-Type": "application/octet-stream" } })).id;
      ref.loading = false;
    } catch (e) { toast(e.message, "error"); S.img.refs = S.img.refs.filter((r) => r !== ref); }
    renderImageRefs();
  }
}

async function generateImage() {
  const prompt = $("#imagePrompt").value.trim();
  if (!prompt) { toast("Describe the image first", "error"); $("#imagePrompt").focus(); return; }
  if (S.img.refs.some((r) => r.loading)) { toast("Reference images are still uploading"); return; }
  try {
    S.img.job = await api("/api/images", { body: { prompt, count: +$("#imageCount").value, aspect: S.img.aspect, photos: S.img.refs.map((r) => r.id) } });
    renderImageJob();
  } catch (e) { toast(e.message, "error"); }
}

function onImageEvent(job) {
  const was = S.img.job?.state === "running" && S.img.job.id === job.id;
  S.img.job = job;
  $("#imageBadge").hidden = job.state !== "running";
  if ($("#view-images").classList.contains("active")) renderImageJob();
  if (was && job.state !== "running") {
    if (job.state === "done") { toast(`${job.images.length} image${job.images.length === 1 ? "" : "s"} saved to Images/`, "ok"); loadImages(); }
    else toast(job.error || `Image ${job.state}`, job.state === "failed" ? "error" : "");
    loadQuota();
  }
}

function renderImageJob() {
  const j = S.img.job;
  $("#imageStopBtn").hidden = j?.state !== "running";
  $("#imageGoBtn").disabled = j?.state === "running";
  $("#imageBadge").hidden = j?.state !== "running";
  if (!j || j.state === "done") { $("#imageJob").innerHTML = ""; return; }
  const last = j.activity[j.activity.length - 1] || "Starting Antigravity…";
  $("#imageJob").innerHTML = j.state === "running"
    ? `<div class="image-job"><div class="shimmer" style="aspect-ratio:${(ASPECT_LABELS[j.aspect] || "1:1").replace(":", "/")}"></div>
        <div><b>Generating ${j.count > 1 ? `${j.count} images` : "an image"}…</b><p>${esc(j.prompt)}</p><small class="muted">${esc(last)}</small></div></div>`
    : `<div class="image-job failed"><div>⚠️</div><div><b>${j.state === "stopped" ? "Stopped" : "No image this time"}</b><p>${esc(j.error || "")}</p></div></div>`;
}

function renderGallery() {
  const g = S.img.gallery;
  $("#gallery").innerHTML = g.map((it) => `
    <figure class="gimg">
      <img src="${vaultImg(it.file)}" alt="${esc(it.prompt)}" loading="lazy" data-zoom="${esc(it.file)}">
      <figcaption><p title="${esc(it.prompt)}">${esc(it.prompt)}</p><small>${esc(new Date(it.date).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }))} · ${esc(ASPECT_LABELS[it.aspect] || "")}</small></figcaption>
      <div class="gactions">
        <button class="btn small" data-img-act="attach" data-file="${esc(it.file)}" title="Attach to the next mission">Use in mission</button>
        <button class="btn small ghost" data-img-act="remix" data-file="${esc(it.file)}" title="Edit this image with a new prompt">Edit</button>
        <button class="btn small ghost" data-img-act="copy" data-file="${esc(it.file)}">${ICON.copy}</button>
        <button class="btn small ghost danger" data-img-act="delete" data-file="${esc(it.file)}">${ICON.trash}</button>
      </div>
    </figure>`).join("") || `<div class="empty">Your generated images will appear here.</div>`;
}

async function imageAction(kind, file) {
  const it = S.img.gallery.find((g) => g.file === file);
  if (!it) return;
  try {
    if (kind === "attach" || kind === "remix") {
      const res = await api("/api/images/attach", { body: { file } });
      const entry = { key: Math.random().toString(36).slice(2), name: res.name, url: vaultImg(file), id: res.id, loading: false };
      if (kind === "attach") { S.photos.push(entry); renderPhotos(); setView("mission"); toast("Image attached to the mission", "ok"); }
      else { S.img.refs = [entry]; renderImageRefs(); $("#imagePrompt").value = ""; $("#imagePrompt").placeholder = "How should this image change?"; $("#imagePrompt").focus(); }
    } else if (kind === "copy") {
      copyText(it.prompt, "Prompt copied");
    } else if (kind === "delete") {
      if (!confirm("Delete this image from the vault's Images folder?")) return;
      S.img.gallery = (await api("/api/images/delete", { body: { file } })).gallery;
      renderGallery();
    }
  } catch (e) { toast(e.message, "error"); }
}

/* ================= Usage & plan limits ================= */
async function loadQuota(fresh = false) {
  try {
    gotQuota(await api(`/api/usage/quota${fresh ? "?fresh=1" : ""}`));
  } catch { /* the sidebar simply shows no limits */ }
}

function gotQuota(found) {
  S.quota = { ...S.quota, ...found };
  renderAgentStatus();
  if ($("#view-usage").classList.contains("active")) renderUsage();
}

const LOW_LEFT = 25;  // the same line as quota.py: under it, the boss gives small jobs only
const askedText = (d) => Date.now() / 1000 - d.asOf < 60 ? "Asked just now" : `Asked ${esc(relTime(new Date(d.asOf * 1000)))}`;
const leftOf = (l) => Math.max(0, Math.round(100 - l.used));

/* "66% left" for one agent: the limit that ends its work first */
function quotaLeft(id) {
  const tight = S.quota?.[id]?.tight;
  return tight ? { left: Math.round(tight.left), window: tight.window, low: tight.left < LOW_LEFT } : null;
}

function quotaMini(id) {
  const d = S.quota?.[id], tight = quotaLeft(id);
  if (!d?.limits?.length) return "";
  if (!tight) {
    const st = d.limits[0].status;
    return st ? `<span class="qmini-text">${st === "allowed" ? "Within plan limit" : `Plan limit: ${esc(st)}`}</span>` : "";
  }
  const all = d.limits.filter((l) => l.used != null).map((l) => `${l.group} · ${l.window}: ${leftOf(l)}% left`).join("\n");
  return `<span class="qmini" title="${esc(all)}"><i class="${tight.low ? "warn" : ""}" style="width:${tight.left}%"></i></span>
    <span class="qmini-text">${tight.low ? "⚠ " : ""}${tight.left}% left · ${esc(tight.window)}</span>`;
}

async function loadUsage() {
  $("#usage").innerHTML = `<div class="empty"><span class="spinner"></span> Reading reports…</div>`;
  loadQuota();  // asking the agents takes a few seconds; the page doesn't wait for it
  try {
    S.history = (await api("/api/usage/history")).history;
    renderUsage();
  } catch (e) { toast(e.message, "error"); }
}

function limitsHTML() {
  return `<div class="limits">${SERIES.slice(0, 4).filter((s) => agentById(s.id)?.found !== false).map((s) => {
    const d = S.quota?.[s.id];
    const rows = d?.limits || [];
    const resets = (l) => l.reset ? "Full again since the last answer" : l.resetsAt ? `Full again ${esc(relTime(new Date(l.resetsAt * 1000)))}` : "";
    return `<div class="limit-card" style="--agent:${s.color}">
      <header><span class="avatar">${s.name[0]}</span><b>${s.name}</b></header>
      ${rows.map((l) => l.used == null
        ? `<div class="limit"><div class="lrow"><span>${esc(l.group)} · ${esc(l.window)}</span><span>${l.status === "allowed" ? `${ICON.check} Within limit` : `⚠ ${esc(l.status || "unknown")}`}</span></div>
           <small class="muted">${resets(l)} · no percentage known</small></div>`
        : `<div class="limit"><div class="lrow"><span>${esc(l.group)} · ${esc(l.window)}</span><span><b>${leftOf(l)}%</b> left</span></div>
           <div class="meter"><i class="${leftOf(l) < LOW_LEFT ? "warn" : ""}" style="width:${leftOf(l)}%"></i></div>
           <small class="muted">${[resets(l), leftOf(l) < LOW_LEFT ? "⚠ low" : ""].filter(Boolean).join(" · ")}</small></div>`).join("")
        || `<div class="muted small-note">${d ? esc(d.note || "No limit information yet.") : `<span class="spinner"></span> Asking ${esc(s.name)}…`}</div>`}
      ${d?.asOf ? `<small class="asof muted">${d.old ? `⚠ ${esc(s.name)} didn't answer just now, so this is an older number. ` : ""}${askedText(d)}</small>` : ""}
    </div>`;
  }).join("")}</div>`;
}

function seriesOf(name) {
  if (/codex/i.test(name)) return "codex";
  if (/claude/i.test(name)) return "claude";
  if (/antigravity/i.test(name)) return "antigravity";
  if (/copilot/i.test(name)) return "copilot";
  if (/synth/i.test(name)) return "synthesis";
  return null;
}

function renderUsage() {
  const all = S.history.filter((m) => Object.keys(m.agents).length);
  const rows = S.usageN ? all.slice(-S.usageN) : all;
  const totals = { tokens: 0, cost: 0, costed: 0 };
  const byAgent = {}, byModel = {};
  for (const m of rows) {
    for (const [name, u] of Object.entries(m.agents)) {
      const id = seriesOf(name);
      const t = u.input + u.output;
      totals.tokens += t;
      if (u.cost != null) { totals.cost += u.cost; totals.costed++; }
      const a = (byAgent[id] = byAgent[id] || { input: 0, cached: 0, output: 0, cost: 0, hasCost: false, missions: 0 });
      a.input += u.input; a.cached += u.cached; a.output += u.output; a.missions++;
      if (u.cost != null) { a.cost += u.cost; a.hasCost = true; }
      for (const model of (u.model || "default").split(",").map((s) => s.trim())) {
        const k = `${id}|${model}`;
        const mm = (byModel[k] = byModel[k] || { id, model, input: 0, output: 0, cost: 0, hasCost: false, runs: 0 });
        mm.input += u.input; mm.output += u.output; mm.runs++;
        if (u.cost != null) { mm.cost += u.cost; mm.hasCost = true; }
      }
    }
  }
  const tiles = `<div class="tiles">
    <div class="tile"><small>Tokens</small><b>${fmtTok(totals.tokens)}</b><span class="muted">${rows.length} mission${rows.length === 1 ? "" : "s"}</span></div>
    <div class="tile"><small>Reported cost</small><b>${totals.costed ? fmtCost(totals.cost) : "—"}</b><span class="muted">Claude Code only reports a price</span></div>
    <div class="tile"><small>Per mission</small><b>${rows.length ? fmtTok(totals.tokens / rows.length) : "—"}</b><span class="muted">average tokens</span></div>
  </div>`;
  const used = SERIES.filter((s) => byAgent[s.id]);
  const chart = rows.length ? usageChart(rows, used) : `<div class="empty">No mission has token usage yet. Run a mission — each agent's usage is recorded when it finishes.</div>`;
  const modelRows = Object.values(byModel).sort((a, b) => b.input + b.output - (a.input + a.output));
  $("#usage").innerHTML = `
    <div class="limits-head"><h3 class="section-title">What is left of your plans</h3><span class="spacer"></span><button class="btn small ghost" data-limits-fresh>Check now</button></div>${limitsHTML()}
    <h3 class="section-title">Missions</h3>${tiles}
    <div class="chart-card">
      <div class="chart-head"><div class="legend">${used.map((s) => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join("")}</div>
        <button class="btn small ghost" data-usage-table>${S.usageTable ? "Show chart" : "Show as table"}</button></div>
      ${S.usageTable ? missionTable(rows) : chart}
    </div>
    <h3 class="section-title">By model</h3>
    <table class="utable"><thead><tr><th>Agent</th><th>Model</th><th class="num">Runs</th><th class="num">Input</th><th class="num">Output</th><th class="num">Cost</th></tr></thead>
      <tbody>${modelRows.map((m) => { const s = SERIES.find((x) => x.id === m.id);
        return `<tr><td><span class="swatch" style="background:${s?.color || "var(--muted)"}"></span>${esc(s?.name || "Other")}</td><td><code>${esc(m.model)}</code></td><td class="num">${m.runs}</td>
        <td class="num">${m.input.toLocaleString()}</td><td class="num">${m.output.toLocaleString()}</td><td class="num">${m.hasCost ? fmtCost(m.cost) : "—"}</td></tr>`; }).join("")
        || `<tr><td colspan="6" class="muted">Nothing recorded yet.</td></tr>`}</tbody></table>`;
}

function missionTable(rows) {
  return `<table class="utable"><thead><tr><th>Mission</th>${SERIES.map((s) => `<th class="num">${s.name}</th>`).join("")}<th class="num">Total</th><th class="num">Cost</th></tr></thead><tbody>
    ${rows.slice().reverse().map((m) => {
      const per = Object.fromEntries(Object.entries(m.agents).map(([n, u]) => [seriesOf(n), u.input + u.output]));
      return `<tr><td>${esc((m.date || m.file).slice(0, 16).replace("T", " "))}</td>${SERIES.map((s) => `<td class="num">${per[s.id] ? per[s.id].toLocaleString() : "—"}</td>`).join("")}
        <td class="num"><b>${m.tokens.toLocaleString()}</b></td><td class="num">${m.cost != null ? fmtCost(m.cost) : "—"}</td></tr>`;
    }).join("")}</tbody></table>`;
}

function usageChart(rows, used) {
  const W = 900, H = 260, L = 52, R = 12, T = 12, B = 34;
  const stacks = rows.map((m) => {
    const per = {};
    for (const [n, u] of Object.entries(m.agents)) { const id = seriesOf(n); if (id) per[id] = (per[id] || 0) + u.input + u.output; }
    return { m, per, total: Object.values(per).reduce((a, b) => a + b, 0) };
  });
  const max = Math.max(1, ...stacks.map((s) => s.total));
  const step = 10 ** Math.floor(Math.log10(max));
  const nice = [1, 2, 2.5, 5, 10].map((k) => k * step).find((v) => v * 4 >= max) || max;
  const top = nice * 4;
  const y = (v) => T + (H - T - B) * (1 - v / top);
  const slot = (W - L - R) / stacks.length;
  const bw = Math.max(4, Math.min(34, slot * 0.62));
  let svg = "";
  for (let i = 0; i <= 4; i++) {
    const v = nice * i, yy = y(v);
    svg += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" class="grid"/><text x="${L - 8}" y="${yy + 4}" class="tick" text-anchor="end">${fmtTok(v)}</text>`;
  }
  stacks.forEach((s, i) => {
    const x = L + slot * i + (slot - bw) / 2;
    let base = 0;
    const segs = used.filter((ser) => s.per[ser.id]);
    segs.forEach((ser, k) => {
      const v = s.per[ser.id];
      const y0 = y(base), y1 = y(base + v);
      const h = Math.max(1, y0 - y1 - (k ? 2 : 0)); // 2px surface gap between stacked segments
      const yTop = y0 - (k ? 2 : 0) - h;
      const r = k === segs.length - 1 ? Math.min(4, h, bw / 2) : 0;
      const d = `M${x},${yTop + h}V${yTop + r}q0,-${r} ${r},-${r}H${x + bw - r}q${r},0 ${r},${r}V${yTop + h}Z`;
      svg += `<path d="${d}" fill="${ser.color}" class="seg" data-tip="${esc(`${ser.name}: ${v.toLocaleString()} tokens`)}" data-mission="${esc(s.m.file)}"/>`;
      base += v;
    });
    svg += `<rect x="${L + slot * i}" y="${T}" width="${slot}" height="${H - T - B}" fill="transparent" class="hit" data-idx="${i}"/>`;
    if (stacks.length <= 16 || i % Math.ceil(stacks.length / 12) === 0) {
      const d = s.m.date ? new Date(s.m.date) : null;
      svg += `<text x="${x + bw / 2}" y="${H - B + 16}" class="tick" text-anchor="middle">${esc(d ? d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "")}</text>`;
    }
  });
  svg += `<line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" class="axis"/>`;
  S._stacks = stacks;
  return `<div class="chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="Tokens per mission, stacked by agent">${svg}</svg><div class="tooltip" id="chartTip" hidden></div></div>`;
}

function chartHover(e) {
  const tip = $("#chartTip");
  if (!tip) return;
  const hit = e.target.closest(".hit");
  if (!hit) { tip.hidden = true; return; }
  const s = S._stacks[+hit.dataset.idx];
  const wrap = e.target.closest(".chart-wrap").getBoundingClientRect();
  tip.innerHTML = `<b>${esc(s.m.date ? new Date(s.m.date).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : s.m.file)}</b>
    ${SERIES.filter((ser) => s.per[ser.id]).map((ser) => `<div><i style="background:${ser.color}"></i>${ser.name}<span>${s.per[ser.id].toLocaleString()}</span></div>`).join("")}
    <div class="sum">Total<span>${s.total.toLocaleString()}</span></div>${s.m.cost != null ? `<div>Cost<span>${fmtCost(s.m.cost)}</span></div>` : ""}<small>Click to open the report</small>`;
  tip.hidden = false;
  const x = e.clientX - wrap.left, yv = e.clientY - wrap.top;
  tip.style.left = `${Math.min(x + 14, wrap.width - 210)}px`;
  tip.style.top = `${Math.max(0, yv - 20)}px`;
}

/* ================= board → mission ================= */
async function runTask(file, override = {}) {
  const task = S.tasks.find((t) => t.file === file);
  const agent = agentByOwner(task?.owner);
  if (!agent) { toast("Set the task's owner to an agent first", "error"); return; }
  if (runActive()) { toast("A mission is already running", "error"); return; }
  try {
    const extras = { ...runExtras(), ...override };  // a project's Run uses the project's repository
    S.run = await api(`/api/tasks/${encodeURIComponent(file)}/run`, { body: { lane: { model: modelOf(agent.id), effort: effortOf(agent.id) },
      repo: extras.repo, budget: extras.budget, minutes: extras.minutes } });
    renderRun();
    setView("mission");
    toast(`${agent.name} is working on “${task.title}”${extras.repo ? " in its own worktree" : ""}`, "ok");
  } catch (e) { toast(e.message, "error"); }
}

/* ================= wiring ================= */
(function wireFeatures() {
  renderOptsPill();
  $("#repoSelect").addEventListener("change", async (e) => {
    S.repoSel = e.target.value;
    store.set("repoSel", S.repoSel);
    renderRepoSelect();
    if (!runActive()) renderLanes();
    if (!S.repoSel) return;
    try {
      const st = await api(`/api/git/status?${q({ repo: S.repoSel })}`);
      toast(st.clean ? `Build mode: each agent gets its own branch of ${st.name} (${st.branch})`
        : `Build mode on ${st.name}. Agents start from the last commit — your ${st.files.length} uncommitted change(s) aren't included.`, st.clean ? "ok" : "");
    } catch (err) { toast(err.message, "error"); }
  });
  $("#optsPill").addEventListener("click", (e) => {
    e.stopPropagation();
    const pop = $("#optsPopover");
    if (pop.hidden) { renderOptsPopover(); pop.hidden = false; } else pop.hidden = true;
  });
  $("#optsPopover").addEventListener("click", (e) => e.stopPropagation());
  $("#optsPopover").addEventListener("input", (e) => {
    const el = e.target.closest("[data-opt]");
    if (!el) return;
    S.runOpts[el.dataset.opt] = el.type === "checkbox" ? el.checked : el.value;
    store.set("runOpts", S.runOpts);
    renderOptsPill();
  });
  document.addEventListener("click", () => { $("#optsPopover").hidden = true; });

  $("#lanes").addEventListener("click", (e) => { const b = e.target.closest("[data-wt]"); if (b) worktreeAction(b.dataset.wt, b.dataset.agent); });
  $("#synthesis").addEventListener("click", (e) => { if (e.target.closest("[data-copy-synth]")) copyText(S.run?.synthesis?.output || "", "Synthesis copied"); });

  // git
  $("#addRepoBtn").addEventListener("click", addRepoModal);
  $("#repoList").addEventListener("click", async (e) => {
    const rm = e.target.closest("[data-remove-repo]");
    if (rm) {
      e.stopPropagation();
      if (!confirm("Remove this repository from Mission Control? The folder itself is not touched.")) return;
      S.repos = (await api("/api/git/repos/remove", { body: { path: rm.dataset.removeRepo } })).repos;
      if (S.git.repo === rm.dataset.removeRepo) { S.git.repo = S.repos[0]?.path || ""; S.git.data = null; }
      renderRepoList(); renderRepoSelect();
      S.git.repo ? refreshGit() : ($("#gitMain").innerHTML = emptyGitHTML());
      return;
    }
    const r = e.target.closest("[data-repo]");
    if (r) selectRepo(r.dataset.repo);
  });
  $("#gitMain").addEventListener("input", (e) => { if (e.target.id === "commitMsg") S.git.msg = e.target.value; });
  $("#gitMain").addEventListener("click", async (e) => {
    const t = e.target;
    const d = S.git.data;
    if (t.closest("[data-add-repo]")) return addRepoModal();
    const tab = t.closest("[data-git-tab]");
    if (tab) { S.git.tab = tab.dataset.gitTab; S.git.sel = null; return renderGit(); }
    const act = t.closest("[data-git]");
    if (act) {
      e.stopPropagation();
      const row = act.closest("[data-file]");
      const path = row.dataset.file, untracked = row.dataset.untracked === "1";
      if (act.dataset.git === "discard" && !confirm(`Discard your changes to ${path}? This can't be undone.`)) return;
      return gitDo(null, () => gitApi(act.dataset.git, { paths: [path], untracked }));
    }
    const all = t.closest("[data-git-all]");
    if (all) {
      const files = d.files.filter((f) => (all.dataset.gitAll === "stage" ? f.unstaged : f.staged)).map((f) => f.path);
      return gitDo(null, () => gitApi(all.dataset.gitAll, { paths: files }));
    }
    const file = t.closest("[data-file]");
    if (file) return showFileDiff(file.dataset.file, file.dataset.staged === "1", file.dataset.untracked === "1");
    const commit = t.closest("[data-sha]");
    if (commit) return showCommit(commit.dataset.sha);
    const c = t.closest("[data-commit]");
    if (c) {
      const message = ($("#commitMsg").value || "").trim();
      if (!message) { toast("Write a commit message", "error"); return $("#commitMsg").focus(); }
      const stagedAny = d.files.some((f) => f.staged);
      const res = await gitDo((r) => r.output.split("\n")[0] || "Committed", () => gitApi("commit", { message, all: !stagedAny }));
      if (!res) return;
      S.git.msg = "";
      if (c.dataset.commit === "push") gitDo("Pushed", () => gitApi("push"));
      else refreshGit();
      return;
    }
    const top = t.closest("[data-git-top]");
    if (top) {
      const k = top.dataset.gitTop;
      if (k === "refresh") return refreshGit();
      if (k === "github") return window.open(`https://github.com/${d.github}`, "_blank");
      if (k === "issue") { const title = prompt("Issue title"); if (title) gitDo("Opened GitHub's new-issue page", () => gitApi("issue", { title })); return; }
      if (k === "push" && !confirm(`Push ${d.branch} to ${d.upstream || "origin"}?`)) return;
      return gitDo({ fetch: "Fetched", pull: "Pulled", push: "Pushed", editor: "", folder: "" }[k] || null, () => gitApi(k));
    }
    const b = t.closest("[data-branch-act]");
    if (b) {
      const k = b.dataset.branchAct, name = b.dataset.branch;
      if (k === "new") { const n = prompt(`New branch from ${d.branch}`); if (n) gitDo(`Switched to ${n}`, () => gitApi("checkout", { branch: n.trim(), create: true })); return; }
      if (k === "switch") return gitDo(`Switched to ${name}`, () => gitApi("checkout", { branch: name }));
      if (k === "editor") return gitApi("editor", { path: b.dataset.path }).catch((err) => toast(err.message, "error"));
      if (k === "compare") {
        const { diff } = await api(`/api/git/diff?${q({ repo: S.git.repo, base: d.branch, branch: name })}`);
        return openModal(`<div class="modal xl"><h2><code>${esc(d.branch)}</code> … <code>${esc(name)}</code></h2><div class="diff-box">${diffHTML(diff)}</div><footer><button class="btn" data-close>Close</button></footer></div>`);
      }
      if (k === "merge") { if (confirm(`Merge ${name} into ${d.branch}?`)) gitDo((r) => r.output.split("\n")[0] || "Merged", () => gitApi("merge", { branch: name })); return; }
      if (k === "pr") { if (confirm(`Push ${name} to GitHub and open a pull request into ${d.branch}?`)) gitDo((r) => (r.via === "gh" ? "Pull request created" : "Pushed — finish the pull request on GitHub"), () => gitApi("pr", { branch: name, base: d.branch, title: name })); return; }
      if (k === "remove") { if (confirm(`Delete the worktree and branch ${name}? Its changes will be lost.`)) gitDo("Removed", () => gitApi("remove-worktree", { path: b.dataset.path, branch: name })); return; }
    }
  });

  // images
  $("#imageGoBtn").addEventListener("click", generateImage);
  $("#imageStopBtn").addEventListener("click", () => api("/api/images/stop", { body: {} }).catch(() => {}));
  $("#imageAttachBtn").addEventListener("click", () => $("#imageFileInput").click());
  $("#imageFileInput").addEventListener("change", (e) => { addImageRefs(e.target.files); e.target.value = ""; });
  $("#imageRefs").addEventListener("click", (e) => {
    const rm = e.target.closest("[data-remove-ref]");
    if (rm) { S.img.refs = S.img.refs.filter((r) => r.key !== rm.dataset.removeRef); renderImageRefs(); }
  });
  $("#aspectSeg").addEventListener("click", (e) => {
    const b = e.target.closest("[data-aspect]");
    if (b) { S.img.aspect = b.dataset.aspect; store.set("imgAspect", S.img.aspect); renderAspect(); }
  });
  $("#gallery").addEventListener("click", (e) => {
    const b = e.target.closest("[data-img-act]");
    if (b) return imageAction(b.dataset.imgAct, b.dataset.file);
    const z = e.target.closest("[data-zoom]");
    if (z) openModal(`<img class="lightbox" src="${z.src}" data-close>`);
  });

  // usage
  $("#usageRange").addEventListener("click", (e) => {
    const b = e.target.closest("[data-n]");
    if (!b) return;
    S.usageN = +b.dataset.n;
    store.set("usageN", S.usageN);
    $$("#usageRange button").forEach((x) => x.classList.toggle("on", x === b));
    renderUsage();
  });
  $$("#usageRange button").forEach((x) => x.classList.toggle("on", +x.dataset.n === S.usageN));
  $("#usage").addEventListener("mousemove", chartHover);
  $("#usage").addEventListener("mouseleave", () => { const tip = $("#chartTip"); if (tip) tip.hidden = true; });
  $("#usage").addEventListener("click", (e) => {
    const fresh = e.target.closest("[data-limits-fresh]");
    if (fresh) { fresh.disabled = true; fresh.innerHTML = `<span class="spinner"></span> Asking…`; return loadQuota(true).then(renderUsage); }
    if (e.target.closest("[data-usage-table]")) { S.usageTable = !S.usageTable; return renderUsage(); }
    const hit = e.target.closest(".hit");
    if (hit) { const m = S._stacks[+hit.dataset.idx].m; S.activeMission = m.file; setView("history"); openMission(m.file); }
  });

  // refresh limits after a mission, and every few minutes
  let wasActive = false;
  setInterval(() => { const now = runActive(); if (wasActive && !now) loadQuota(); wasActive = now; }, 2000);
  setInterval(() => loadQuota(), 5 * 60 * 1000);
  loadRepos();
  loadQuota();
  api("/api/images").then((r) => { if (r.job) onImageEvent(r.job); }).catch(() => {});
})();
