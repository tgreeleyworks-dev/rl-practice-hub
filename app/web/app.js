"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const api = {
  get: (p) => fetch("/api/" + p).then((r) => r.json()),
  post: (p, body = {}) => fetch("/api/" + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json()),
};

const S = {
  bots: [], ranks: [], params: {}, settings: {}, status: null, reports: [], modes: [],
  setup: { set: "v5", mode: "Soccar", map: "", format: 2, team: 0, buddy: "mine", picks: { 0: [], 1: [] } },
  report: null, reportTab: null, lastReportSeen: null,
};
const DEFAULT_BOT = "Ripple v1.1";
const DEFAULT_RANK = 19; // Grand Champion I

// ------------------------------------------------------------------ helpers
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast on" + (err ? " err" : "");
  clearTimeout(t._h);
  t._h = setTimeout(() => (t.className = "toast"), 4200);
}
function confirmBox(title, text, yes = "OK") {
  return new Promise((res) => {
    $("#mTitle").textContent = title; $("#mText").textContent = text; $("#mYes").textContent = yes;
    $("#modal").classList.add("on");
    const done = (v) => { $("#modal").classList.remove("on"); res(v); };
    $("#mYes").onclick = () => done(true); $("#mNo").onclick = () => done(false);
  });
}
function setDot(id, cls) { $(id).className = "dot " + cls; }
function busy(btn, on, label) {
  if (on) { btn._html = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spin"></span>${label || ""}`; }
  else { btn.disabled = false; if (btn._html) btn.innerHTML = btn._html; }
}
function seg(id, onChange) {
  $$(`#${id} button`).forEach((b) => b.addEventListener("click", () => {
    $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b));
    onChange(b.dataset.v);
  }));
}
function setSeg(id, v) { $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x.dataset.v === String(v))); }
const rankName = (i) => (S.ranks.find((r) => r.index === +i) || {}).name || "";
const botByPath = (p) => S.bots.find((b) => b.path === p);
const botByName = (n, set) => S.bots.find((b) => b.name === n && b.set === set && b.ready);

function md(text) {
  const lines = esc(text).split(/\r?\n/);
  let html = "", inList = false;
  for (let l of lines) {
    l = l.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    const h = l.match(/^#{1,4}\s+(.*)/), li = l.match(/^\s*[-*]\s+(.*)/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${li[1]}</li>`; continue; }
    if (inList) { html += "</ul>"; inList = false; }
    if (h) html += `<h3>${h[1]}</h3>`; else if (l.trim()) html += `<p>${l}</p>`;
  }
  return html + (inList ? "</ul>" : "");
}

// ------------------------------------------------------------------ navigation
function show(page) {
  $$(".page").forEach((p) => p.classList.toggle("on", p.id === "page-" + page));
  $$(".nav button").forEach((b) => b.classList.toggle("on", b.dataset.page === page || (page === "report" && b.dataset.page === "reports")));
  if (page === "reports") loadReports();
  if (page === "library") renderLibrary();
  if (page === "career") loadCareer();
  if (page === "reports") { S.lastReportSeen = S.status?.session?.last_report; $("#repBadge").hidden = true; }
  $("main").scrollTop = 0;
}
$$(".nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.page)));

// ------------------------------------------------------------------ status
async function refreshStatus() {
  let st;
  try { st = await api.get("status"); } catch { return; }
  if (S.uiVersion && st.ui_version && st.ui_version !== S.uiVersion) return location.reload();
  S.uiVersion = st.ui_version;
  S.status = st;
  renderCrashes(st.session.crashes || []);
  const ip = st.radmin.ip;
  $("#footIp").textContent = ip || "not connected";
  $("#sIp").textContent = ip || "Radmin VPN not connected";
  if (ip) { setDot("#dVpn", "good"); $("#tVpn").textContent = `Your IP ${ip}`; }
  else if (st.radmin.installed) { setDot("#dVpn", "warn"); $("#tVpn").textContent = "Installed, not connected"; }
  else { setDot("#dVpn", "bad"); $("#tVpn").textContent = "Not installed (Install / Repair)"; }

  setDot("#dRp", st.rocket_plugin ? "good" : "bad");
  $("#tRp").textContent = st.rocket_plugin ? "Installed · Home key in game" : "Missing: BakkesMod F2 → Plugins → install ID 26";

  const b = st.bots;
  if (!b.loaded) { setDot("#dBots", "warn"); $("#tBots").textContent = "Loading bot list…"; }
  else if (b.error) { setDot("#dBots", "bad"); $("#tBots").textContent = b.error; }
  else { setDot("#dBots", b.classic_problems ? "warn" : "good"); $("#tBots").textContent = `${b.v5} human-style · ${b.classic} classic` + (b.classic_problems ? ` · ${b.classic_problems} need repair` : ""); }

  const rl = st.rl, rlBtn = $("#btnStartRl");
  const rlText = { off: "Not running", rlbot: "Running · RLBot mode, no anti-cheat", eac: "Running WITH anti-cheat: restart it here", plain: "Not started for RLBot: restart it here" };
  setDot("#dRl", rl === "rlbot" ? "good" : rl === "off" ? "warn" : "bad");
  $("#tRl").textContent = rlText[rl] || rl;
  if (!rlBtn._busy) { rlBtn.disabled = rl === "rlbot"; rlBtn.textContent = rl === "rlbot" ? "Running" : rl === "off" ? "Start Rocket League" : "Restart without anti-cheat"; }

  renderLive(st.session);
  if (st.session.last_report && st.session.last_report !== S.lastReportSeen && !$("#page-reports").classList.contains("on")) {
    if (S._announced !== st.session.last_report) { S._announced = st.session.last_report; toast("Match analyzed: your coaching report is ready."); }
    $("#repBadge").hidden = false; $("#repBadge").textContent = "new";
  }
  if (S.report && $("#page-report").classList.contains("on")) {
    const pending = Object.entries(st.ai_jobs || {}).filter(([k, v]) => k.startsWith(S.report.id + ":"));
    if (pending.some(([k, v]) => v !== "running") && pending.some(([k]) => S._aiWatch?.has(k))) {
      for (const [k, v] of pending) if (S._aiWatch?.has(k) && v !== "running") { S._aiWatch.delete(k); if (v.startsWith("error")) toast(v.slice(7), true); openReport(S.report.id, true); }
    }
  }
}

function renderCrashes(list) {
  const box = $("#crashBox");
  if (!list.length) { box.hidden = true; return; }
  const names = [...new Set(list.map((c) => c.name))].join(", ");
  const tail = list[list.length - 1].tail || [];
  box.hidden = false;
  box.innerHTML = `<b>${esc(names)} crashed.</b> RLBot waits for every bot before the kickoff, so the ball won't drop until you click <b>Remove bots</b>. Check that the game mode and map match what you hosted, or pick a bot built for this mode.${tail.length ? `<code>${esc(tail.join("\n"))}</code>` : ""}`;
}

function modeOf(id) { return S.modes.find((m) => m.id === id) || S.modes[0]; }
function renderModes() {
  if (!S.modes.length) return;
  const m = modeOf(S.setup.mode);
  S.setup.mode = m.id;
  $("#selMode").innerHTML = S.modes.map((x) => `<option value="${x.id}" ${x.id === m.id ? "selected" : ""}>${esc(x.label)}</option>`).join("");
  const all = m.groups.flatMap((g) => g.maps.map((x) => x.key));
  if (!all.includes(S.setup.map)) S.setup.map = m.default;
  $("#selMap").innerHTML = m.groups.map((g) => `<optgroup label="${esc(g.label)}">${g.maps.map((x) =>
    `<option value="${esc(x.key)}" ${x.key === S.setup.map ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</optgroup>`).join("");
  $("#selMap").disabled = all.length < 2;
}
function modeNote() {
  const m = modeOf(S.setup.mode);
  if (!m || m.id === "Soccar") return "";
  const fit = S.bots.filter((b) => b.set === S.setup.set && b.ready && madeFor(b, m)).map((b) => b.name);
  const otherSet = S.setup.set === "v5" ? "Classic bots" : "Human-style bots";
  const otherFit = S.bots.filter((b) => b.set !== S.setup.set && b.ready && madeFor(b, m)).map((b) => b.name);
  let s = `<br><b>${esc(m.label)}:</b> pick the same mode and map you hosted in Rocket Plugin. Bots play at full strength here (the rank scale is built for Soccar). `;
  if (m.strict) {
    s += fit.length ? `Only bots made for ${esc(m.label)} can play it: <b>${esc(fit.join(", "))}</b>. `
      : `<b>No ${S.setup.set === "v5" ? "human-style" : "classic"} bot can play ${esc(m.label)}.</b> `;
    if (otherFit.length) s += `${otherSet} for ${esc(m.label)}: ${esc(otherFit.join(", "))}. `;
  } else {
    s += fit.length ? `Made for ${esc(m.label)}: <b>${esc(fit.join(", "))}</b>. The rest are Soccar bots that play it as best they can. ` : `All bots here are Soccar bots that play it as best they can. `;
  }
  if (!m.reports) s += `No coaching report in this mode (it needs the standard field).`;
  if (S.setup.set === "classic" && !m.classic) s += ` Classic bots can't play ${esc(m.label)}.`;
  return s;
}

function renderLive(sess) {
  const rec = sess.rec;
  $("#btnFinish").disabled = !sess.recording;
  $("#btnStop").disabled = !(sess.recording || S.status?.rl === "rlbot");
  $("#recChip").innerHTML = sess.recording ? `<span class="chip rec">Recording</span>` : "";
  const chip = $("#liveChip");
  if (!rec) { chip.className = "chip"; chip.textContent = "Idle"; $("#live").innerHTML = `<div class="empty">No match yet.<br>Host in Rocket Plugin, then add bots.</div>`; return; }
  chip.className = rec.live ? "chip good" : "chip warn";
  chip.textContent = rec.live ? (rec.phase === "active" ? "Live" : rec.phase[0].toUpperCase() + rec.phase.slice(1)) : "Waiting for game";
  const clock = Math.max(0, Math.round(rec.clock));
  const players = Object.values(rec.players || {});
  const pl = players.sort((a, b) => a.team - b.team).map((p) =>
    `<div><span class="tdot" style="background:${p.team ? "var(--orange)" : "var(--blue)"}"></span>${esc(p.name)}${p.bot ? ` <span class="chip">bot</span>` : ` <span class="chip acc">human</span>`}</div>`).join("");
  $("#live").innerHTML = `
    <div class="score"><div class="n b">${rec.score[0]}</div><div class="clock">${Math.floor(clock / 60)}:${String(clock % 60).padStart(2, "0")}</div><div class="n o">${rec.score[1]}</div></div>
    <div class="plist">${pl || '<div class="muted">Waiting for players…</div>'}</div>
    <div class="small muted" style="margin-top:12px">Recording all cars and the ball for your report.</div>`;
}

// ------------------------------------------------------------------ setup / slots
function layout() {
  const { format, team, buddy } = S.setup;
  const humans = { 0: [], 1: [] };
  humans[team].push("you");
  if (buddy === "mine") humans[team].push("buddy");
  if (buddy === "other") humans[1 - team].push("buddy");
  const out = {};
  for (const t of [0, 1]) {
    const h = humans[t].slice(0, format);
    out[t] = h.map((k) => ({ kind: k })).concat(Array.from({ length: Math.max(0, format - h.length) }, () => ({ kind: "bot" })));
  }
  return out;
}

// bots that can play the selected mode (Hoops/Dropshot: only bots made for it)
const madeFor = (b, m) => m && (b.tags || []).some((t) => m.tags.includes(String(t).trim().toLowerCase()));
function modeBots() {
  const m = modeOf(S.setup.mode);
  return S.bots.filter((b) => b.set === S.setup.set && b.ready && (!m || !m.strict || madeFor(b, m)));
}
function botOptions(selected) {
  const set = S.setup.set;
  const m = modeOf(S.setup.mode);
  const list = modeBots();
  const opt = (b) => `<option value="${esc(b.path)}" ${b.path === selected ? "selected" : ""}>${esc(b.name)}${b.skill ? ` · ${esc(b.skill)}` : ""}</option>`;
  let html = `<option value="">(empty)</option>`;
  if (m && m.id !== "Soccar") {
    const made = list.filter((b) => madeFor(b, m)), rest = list.filter((b) => !madeFor(b, m));
    if (made.length) html += `<optgroup label="Made for ${esc(m.label)}">${made.map(opt).join("")}</optgroup>`;
    if (rest.length) html += `<optgroup label="Soccar bots (play it as best they can)">${rest.map(opt).join("")}</optgroup>`;
    return html;
  }
  if (set === "v5") {
    const rec = list.filter((b) => b.recommended), rk = list.filter((b) => b.rankable && !b.recommended), other = list.filter((b) => !b.rankable);
    if (rec.length) html += `<optgroup label="Recommended: most human-like">${rec.map(opt).join("")}</optgroup>`;
    html += `<optgroup label="Rank-adjustable">${rk.map(opt).join("")}</optgroup>`;
    if (other.length) html += `<optgroup label="Fun / fixed">${other.map(opt).join("")}</optgroup>`;
  } else html += list.map(opt).join("");
  return html;
}
const shortRank = (n) => n.replace("Grand Champion", "GC").replace("Champion", "Champ").replace("Platinum", "Plat");
function rankOptions(sel, short = false) {
  return S.ranks.map((r) => `<option value="${r.index}" ${+sel === r.index ? "selected" : ""}>${esc(short ? shortRank(r.name) : r.name)}${r.index === 22 ? " (full)" : ""}</option>`).join("");
}

function renderSlots() {
  const L = layout();
  const set = S.setup.set;
  for (const t of [0, 1]) {
    const picks = S.setup.picks[t] || [];
    let bi = 0, html = "";
    for (const slot of L[t]) {
      if (slot.kind !== "bot") {
        const you = slot.kind === "you";
        html += `<div class="slot"><div class="human"><div class="avatar">${you ? "You" : "B"}</div><div><b>${you ? "You" : "Your buddy"}</b>
          <div class="small muted">${you ? "Hosting in Rocket Plugin" : "Joins with your Radmin IP"}</div></div></div></div>`;
        continue;
      }
      const p = picks[bi] || {};
      const bot = botByPath(p.path);
      const soccar = (S.setup.mode || "Soccar") === "Soccar";
      const showRank = set === "v5" && bot && bot.rankable && soccar;
      html += `<div class="slot" data-team="${t}" data-i="${bi}">
        <select class="sBot">${botOptions(p.path)}</select>
        ${showRank ? `<select class="sRank" title="${bot.kilobyte ? "Kilobyte's own rank model" : "Human-style rank"}">${rankOptions(p.rank ?? DEFAULT_RANK, true)}</select>` : `<div class="rank-na">${set === "v5" ? (bot ? (bot.rankable && !soccar ? "full strength" : "fixed level") : "") : bot?.skill || ""}</div>`}
      </div>`;
      bi++;
    }
    $("#slots" + t).innerHTML = html;
    const nb = L[t].filter((s) => s.kind === "bot").length;
    $(t ? "#orangeCount" : "#blueCount").textContent = `${L[t].length - nb} human · ${nb} bot${nb === 1 ? "" : "s"}`;
  }
  $$(".slot[data-team]").forEach((el) => {
    const t = +el.dataset.team, i = +el.dataset.i;
    const p = (S.setup.picks[t][i] ||= {});
    $(".sBot", el).onchange = (e) => { p.path = e.target.value; if (p.rank == null) p.rank = DEFAULT_RANK; renderSlots(); saveSetup(); };
    const r = $(".sRank", el);
    if (r) r.onchange = (e) => { p.rank = +e.target.value; saveSetup(); };
  });
  $("#rankAllWrap").style.display = set === "v5" && (S.setup.mode || "Soccar") === "Soccar" ? "" : "none";
  $("#setHint").innerHTML = set === "v5"
    ? `<b>Human-style bots</b> get human reaction time and imprecision for the rank you pick. <b>Ripple v1.1</b> is the most realistic. Matches are recorded and analyzed for your coaching report.`
    : `<b>Classic bots</b> run on the older RLBot framework at their own fixed level. No rank control or coaching report.`;
  $("#setHint").innerHTML += modeNote();
}

function saveSetup() { try { localStorage.setItem("setup", JSON.stringify(S.setup)); } catch {} }
function loadSetup() {
  try { const s = JSON.parse(localStorage.getItem("setup")); if (s && s.picks) S.setup = Object.assign(S.setup, s); } catch {}
  setSeg("segSet", S.setup.set); setSeg("segFormat", S.setup.format); setSeg("segTeam", S.setup.team); $("#selBuddy").value = S.setup.buddy; renderModes();
}
function ensureDefaults() {
  // First run: Ripple v1.1 at GC I in every open bot seat.
  const ripple = botByName(DEFAULT_BOT, "v5");
  const L = layout();
  const m = modeOf(S.setup.mode);
  const ok = modeBots();
  for (const t of [0, 1]) {
    const n = L[t].filter((s) => s.kind === "bot").length;
    S.setup.picks[t] ||= [];
    for (let i = 0; i < n; i++) {
      const p = (S.setup.picks[t][i] ||= {});
      if (p.path && !botByPath(p.path)) p.path = "";
      if (p.path === undefined && ripple && S.setup.set === "v5") { p.path = ripple.path; p.rank = DEFAULT_RANK; }
      // a bot that can't play this mode: swap in one made for it (or leave the seat empty)
      if (m && m.strict && !ok.some((b) => b.path === p.path)) p.path = ok[0] ? ok[0].path : "";
    }
  }
}

seg("segSet", (v) => { S.setup.set = v; ensureDefaults(); renderSlots(); saveSetup(); });
seg("segFormat", (v) => { S.setup.format = +v; ensureDefaults(); renderSlots(); saveSetup(); });
$("#selMode").onchange = (e) => {
  // each mode keeps its own lineup, so a Hoops lineup doesn't wipe your Soccar one
  const old = S.setup.mode, nu = e.target.value;
  S.setup.saved ||= {};
  S.setup.saved[old] = JSON.parse(JSON.stringify(S.setup.picks));
  const keep = !modeOf(old)?.strict && !modeOf(nu)?.strict;   // standard-field modes share bots fine
  S.setup.picks = S.setup.saved[nu] ? JSON.parse(JSON.stringify(S.setup.saved[nu])) : keep ? S.setup.picks : { 0: [], 1: [] };
  S.setup.mode = nu; S.setup.map = "";
  renderModes(); ensureDefaults(); renderSlots(); saveSetup();
};
$("#selMap").onchange = (e) => { S.setup.map = e.target.value; saveSetup(); };
seg("segTeam", (v) => { S.setup.team = +v; ensureDefaults(); renderSlots(); saveSetup(); });
$("#selBuddy").onchange = (e) => { S.setup.buddy = e.target.value; ensureDefaults(); renderSlots(); saveSetup(); };
$("#selRankAll").onchange = (e) => {
  if (!e.target.value) return;
  for (const t of [0, 1]) for (const p of S.setup.picks[t] || []) if (p) p.rank = +e.target.value;
  renderSlots(); saveSetup(); e.target.value = "";
};

function payload() {
  const L = layout(), out = { set: S.setup.set, game_mode: S.setup.mode || "Soccar", game_map: S.setup.map || "", human_team: S.setup.team, blue: [], orange: [] };
  for (const t of [0, 1]) {
    const n = L[t].filter((s) => s.kind === "bot").length;
    for (let i = 0; i < n; i++) {
      const p = S.setup.picks[t][i];
      const bot = p && botByPath(p.path);
      if (!bot) continue;
      const rank = p.rank ?? DEFAULT_RANK;
      const style = !bot.rankable ? "full" : bot.kilobyte ? "native" : "human";
      (t ? out.orange : out.blue).push({ path: bot.path, name: bot.name, rank, style });
    }
  }
  return out;
}

$("#btnSpawn").onclick = async (e) => {
  const body = payload();
  if (!body.blue.length && !body.orange.length) return toast("Pick at least one bot.", true);
  const btn = e.currentTarget; busy(btn, true, "Adding bots…");
  try {
    const r = await api.post("spawn", body);
    toast(r.ok ? r.message : r.error, !r.ok);
  } finally { busy(btn, false); refreshStatus(); }
};
$("#btnHost").onclick = async (e) => {
  const body = payload();
  if (!body.blue.length && !body.orange.length) return toast("Pick at least one bot.", true);
  if (S.status?.session?.recording && !(await confirmBox("Start a new match?", "This ends the current match (its coaching report is saved) and loads the new map.", "Start new match"))) return;
  const btn = e.currentTarget; busy(btn, true, "Loading map…");
  try {
    const r = await api.post("host", body);
    toast(r.ok ? "Match hosted. Friends can join on port 7777. " + r.message : r.error, !r.ok);
  } finally { busy(btn, false); refreshStatus(); }
};
$("#btnFinish").onclick = async (e) => {
  const btn = e.currentTarget; busy(btn, true, "Analyzing…");
  try {
    const r = await api.post("finish");
    if (r.ok) { toast("Report ready."); openReport(r.id); } else toast(r.error, true);
  } finally { busy(btn, false); refreshStatus(); }
};
$("#btnStop").onclick = async (e) => {
  if (!(await confirmBox("Remove bots?", "This removes the bots from the match and builds your coaching report from what was recorded.", "Remove bots"))) return;
  const btn = e.currentTarget; busy(btn, true, "Removing…");
  try {
    const r = await api.post("stop");
    if (r.report?.ok) { toast("Bots removed. Report ready."); openReport(r.report.id); }
    else toast(r.report?.error || "Bots removed.", !!r.report?.error);
  } finally { busy(btn, false); refreshStatus(); }
};
$("#btnStartRl").onclick = async (e) => {
  const btn = e.currentTarget; btn._busy = true; busy(btn, true, "Starting…");
  try {
    let r = await api.post("rl/start");
    if (r.needs_restart && (await confirmBox("Restart Rocket League?", r.error, "Restart"))) r = await api.post("rl/start", { force: true });
    if (r.message || r.error) toast(r.message || r.error, !r.ok);
  } finally { btn._busy = false; busy(btn, false); refreshStatus(); }
};
// ------------------------------------------------------------------ career (played in game; this is a summary)
async function loadCareer() {
  const c = await api.get("career");
  const box = $("#careerBox");
  if (!c.exists) {
    box.innerHTML = `<div class="card"><h3 style="margin-top:0">No career yet</h3>
      <p class="muted">Press <b>Open career</b>. Create your player, pick your region and choose where you start: high school, college or the bubble.</p></div>`;
    return;
  }
  const p = c.player, t = c.team, s = c.series;
  const roster = (team) => (team.players || []).map((x) => `<div>${x.you ? "<b>" + esc(x.name) + " (you)</b>" : esc(x.name)} <span class="muted small">${esc(x.rank || "")} · ${x.rating}</span></div>`).join("");
  box.innerHTML = `
    <div class="grid g2" style="margin-bottom:16px">
      <div class="card"><div class="muted small">${esc(c.tier_name)} · ${esc(p.region_name)}</div>
        <h2 style="margin:4px 0">${esc(p.name)}</h2>
        <div>${esc(t.name || "No team")} · rating ${p.rating} (${esc(p.rank)})</div>
        <div class="muted small" style="margin-top:6px">Series won ${p.series_won}, lost ${p.series_lost} · games ${p.games}, won ${p.wins}</div>
        <div style="margin-top:10px">${roster(t)}</div></div>
      <div class="card"><div class="muted small">${esc(c.event?.name || "Pick your next step")}</div>
        ${s ? `<h3 style="margin:4px 0">${esc(s.label)}: vs ${esc(s.opponent.name)}</h3>
               <div>Series ${s.wins}-${s.losses} (best of ${s.bo})</div><div style="margin-top:10px">${roster(s.opponent)}</div>`
            : `<p class="muted">No series waiting. Continue in the career hub.</p>`}
        ${c.offers.length ? `<p><b>${c.offers.length} offer(s)</b> waiting in the career hub.</p>` : ""}</div>
    </div>
    <div class="card"><h3 style="margin-top:0">News</h3>${c.news.slice(0, 10).map((n) => `<div class="small" style="margin:4px 0">${esc(n.text)}</div>`).join("")}</div>`;
}
$("#btnCareerPlay").onclick = async (e) => {
  const btn = e.currentTarget; busy(btn, true, "Opening…");
  try { await api.post("career/show"); }   // the hub starts Rocket League itself when you press Play
  finally { busy(btn, false); }
};

function copyJoin() {
  const ip = S.status?.radmin?.ip;
  if (!ip) return toast("Radmin VPN isn't connected yet.", true);
  const text = `Join my Rocket League LAN match:\n1. Connect to my Radmin VPN network\n2. Start Rocket League with the "Rocket League LAN" shortcut (no anti-cheat)\n3. Press Home (Rocket Plugin) > Join > IP ${ip}  port 7777`;
  navigator.clipboard.writeText(text).then(() => toast("Join info copied. Paste it to your buddy."), () => toast(text));
}
$("#btnCopyJoin").onclick = copyJoin; $("#btnCopyJoin2").onclick = copyJoin;
$$("[data-open]").forEach((b) => b.addEventListener("click", () => {
  api.post("open", { what: b.dataset.open });
  if (b.dataset.open === "repair") toast("Installer opened in a new window.");
}));
$$("[data-goto]").forEach((b) => b.addEventListener("click", () => show(b.dataset.goto)));

// ------------------------------------------------------------------ setup (first run + updates)
const SETUP_ACT = {
  rlbot: (i) => (i.ok ? "Check for bot updates" : "Download & install"),
  bakkesmod: () => "Get BakkesMod",
  rocket_plugin: () => "Show me how",
  host_plugin: () => "Install",
  radmin: () => "Install",
  claude: (i) => (i.detail.startsWith("Installed") ? "Sign in" : "Install & sign in"),
  classic: () => "Set up classic bots",
};
async function loadSetup2(quiet) {
  let st;
  try { st = await api.get("setup"); } catch { return null; }
  S.setupState = st;
  const missing = st.items.filter((i) => i.required && !i.ok).length;
  $("#setupBadge").hidden = !missing; $("#setupBadge").textContent = missing;
  $("#footVer").textContent = "Version " + st.version;
  const groups = [["Required", st.items.filter((i) => i.required)], ["Optional", st.items.filter((i) => !i.required)]];
  $("#setupList").innerHTML = groups.map(([g, items]) => `<div class="setup-g">${g}</div>` + items.map((i) => {
    const job = st.jobs[i.id];
    const running = job && job.state === "running";
    const act = SETUP_ACT[i.id] && !(i.ok && i.id !== "rlbot") ? SETUP_ACT[i.id](i) : "";
    return `<div class="card setup-item">
      <span class="dot ${i.ok ? "good" : i.required ? "bad" : "warn"}"></span>
      <div class="si-main"><div class="t">${esc(i.title)}</div><div class="d">${esc(i.detail)}</div>
        ${job ? `<div class="small ${job.state === "error" ? "bad" : "muted"}" style="margin-top:6px">${running ? '<span class="spin"></span> ' : ""}${esc(job.msg)}</div>` : ""}
        ${running && job.pct != null ? `<div class="pbar"><div style="width:${job.pct}%"></div></div>` : ""}</div>
      ${act ? `<button class="btn sm ${i.required && !i.ok ? "primary" : ""}" data-step="${i.id}" ${running ? "disabled" : ""}>${esc(act)}</button>` : ""}
    </div>`;
  }).join("")).join("");
  $$("#setupList [data-step]").forEach((b) => (b.onclick = async () => {
    const r = await api.post("setup", { what: b.dataset.step });
    if (r.message) toast(r.message); else if (!r.ok) toast(r.error, true);
    loadSetup2(true);
  }));
  renderUpdate(st.update);
  const rj = st.jobs.rlbot?.state;
  if (S._rlbotJob === "running" && rj === "done") {     // new bots: reload the list once the hub has it
    setTimeout(async () => { const b = await api.get("bots"); S.bots = b.bots || []; ensureDefaults(); renderSlots(); renderLibrary(); }, 4000);
  }
  S._rlbotJob = rj;
  const anyRunning = Object.values(st.jobs).some((j) => j.state === "running");
  clearTimeout(S._setupT);
  S._setupT = setTimeout(() => loadSetup2(true), anyRunning ? 1000 : 5000);
  return st;
}
function renderUpdate(u) {
  const box = $("#updBox"), up = u && u.available;
  const job = S.setupState?.jobs?.update;
  box.hidden = !up;
  if (!up) return;
  box.innerHTML = `<b>Update available: version ${esc(up.version)}</b> <span class="muted">(you have ${esc(S.setupState.version)})</span>
    ${job ? `<div class="small" style="margin-top:6px">${esc(job.msg)}</div>` : ""}
    ${job?.state === "running" && job.pct === 100 ? `<div class="small muted" style="margin-top:6px">The app closes and reopens by itself. If it hasn't reopened after 2 minutes (antivirus can block the installer), close this window and run the installer from <a href="https://github.com/${esc(S.setupState.repo || "")}/releases/latest" target="_blank">the releases page</a>.</div>` : ""}
    <div class="row" style="margin-top:10px"><button class="btn primary sm" id="btnUpd" ${job?.state === "running" ? "disabled" : ""}>Install update</button></div>`;
  $("#btnUpd").onclick = async () => { await api.post("setup", { what: "update_install" }); loadSetup2(true); };
}
$("#btnSetupCheck").onclick = async () => { await api.post("setup", { what: "update_check" }); await loadSetup2(); toast("Checked."); };

// ------------------------------------------------------------------ reports
function resultFor(score, team) {
  if (team == null || !score) return null;
  const me = score[team], them = score[1 - team];
  return me > them ? "win" : me < them ? "loss" : "draw";
}
function myPlayer(players) {
  const me = (S.settings.my_name || "").toLowerCase();
  return players.find((p) => p.name.toLowerCase() === me) || players[0];
}
async function loadReports() {
  const r = await api.get("reports");
  S.reports = r.reports || [];
  const el = $("#repList");
  if (!S.reports.length) { el.innerHTML = `<div class="card empty">No reports yet.<br>Play a match against human-style bots and it shows up here when the match ends.</div>`; return; }
  el.innerHTML = S.reports.map((x) => {
    const me = myPlayer(x.players || []);
    const res = me ? resultFor(x.score, me.team) : null;
    const opp = (x.opponents || []).filter((o) => !me || o.team !== me.team);
    const oppTxt = opp.length ? opp.map((o) => `${esc(o.name)}${o.style !== "full" && o.rank_name ? ` (${esc(o.rank_name)})` : ""}`).join(", ") : "—";
    const d = x.created ? new Date(x.created) : null;
    return `<div class="card rep-item" data-id="${esc(x.id)}">
      <div class="rep-score"><span class="b">${x.score?.[0] ?? 0}</span> – <span class="o">${x.score?.[1] ?? 0}</span></div>
      <div><div style="font-weight:600">vs ${oppTxt}</div><div class="small muted">${d ? d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : ""} · ${x.duration_min} min · ${(x.players || []).map((p) => esc(p.name)).join(", ")}</div></div>
      <div>${res ? `<span class="result ${res}">${res.toUpperCase()}</span>` : ""}</div></div>`;
  }).join("");
  $$(".rep-item").forEach((el) => el.addEventListener("click", () => openReport(el.dataset.id)));
}

async function openReport(id, keepTab) {
  const r = await api.get("reports/" + id);
  if (r.ok === false) return toast(r.error, true);
  S.report = r;
  const players = Object.entries(r.players).map(([pid, p]) => ({ pid, ...p }));
  if (!keepTab || !r.players[S.reportTab]) S.reportTab = (myPlayer(players) || {}).pid;
  const me = r.players[S.reportTab];
  const res = me ? resultFor(r.score, me.team) : null;
  $("#rTitle").innerHTML = `<span style="color:var(--blue)">${r.score[0]}</span> – <span style="color:var(--orange)">${r.score[1]}</span> ${res ? `<span class="result ${res}" style="vertical-align:middle; margin-left:8px">${res.toUpperCase()}</span>` : ""}`;
  const opp = (r.opponents || []).filter((o) => !me || o.team !== me.team);
  $("#rSub").textContent = `${new Date(r.created).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })} · ${r.duration_min} min played` +
    (opp.length ? ` · vs ${opp.map((o) => o.name + (o.style !== "full" && o.rank_name ? ` (${o.rank_name})` : "")).join(", ")}` : "");
  $("#rTabs").innerHTML = players.map((p) => `<button data-pid="${esc(p.pid)}" class="${p.pid === S.reportTab ? "on" : ""}">${esc(p.name)}</button>`).join("");
  $$("#rTabs button").forEach((b) => b.addEventListener("click", () => { S.reportTab = b.dataset.pid; openReport(id, true); }));
  renderReportBody();
  if (!$("#page-report").classList.contains("on")) show("report");
}

// ------------------------------------------------------------------ benchmark chart (ballchasing data, any playlist/rank)
const BENCH_RANK_ORDER = ["999", "19.9", "19.3", "19.2", "19.1", "19", "18", "17", "16", "15", "14", "13", "12", "11", "10", "9", "8", "7", "6", "5", "4", "3", "2", "1"];
function nearestRank(pl, rk) {
  const have = Object.keys(S.bench?.data?.[pl] || {});
  if (!have.length) return rk;
  return have.reduce((a, b) => Math.abs(+b - +rk) < Math.abs(+a - +rk) ? b : a);
}
function benchSel(r) {
  // the viewer's last choice, else this match's own playlist at Grand Champion
  let s = null;
  try { s = JSON.parse(localStorage.getItem("benchSel")); } catch {}
  const pl = s?.playlist && S.bench?.data?.[s.playlist] ? s.playlist : (r.bench?.playlist || "2v2");
  const rk = s?.rank && S.bench?.data?.[pl]?.[s.rank] ? s.rank : nearestRank(pl, r.bench?.rank || "19");
  return { playlist: pl, rank: rk };
}
function benchLabel(sel) {
  const rn = S.bench?.ranks?.[sel.rank] || sel.rank;
  return `${rn} ${sel.playlist.includes("v") ? sel.playlist : (S.bench?.playlists?.[sel.playlist] || sel.playlist).replace("Ranked ", "")}`;
}
function benchPlaylistOptions(cur) {
  return Object.entries(S.bench?.playlists || {}).map(([k, v]) => `<option value="${esc(k)}" ${k === cur ? "selected" : ""}>${esc(v)}</option>`).join("");
}
function benchRankOptions(pl, cur) {
  const have = S.bench?.data?.[pl] || {};
  return BENCH_RANK_ORDER.filter((k) => have[k]).map((k) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(S.bench.ranks[k] || k)}</option>`).join("");
}
function benchFor(pl, rk) {
  // a metric missing at a thin-data rank falls back to the nearest rank that has it
  const data = S.bench?.data?.[pl] || {}, out = {};
  for (const k of Object.keys(S.bench?.metrics || {})) {
    const have = Object.keys(data).filter((r) => data[r][k]);
    if (!have.length) continue;
    const r = have.reduce((a, b) => Math.abs(+b - +rk) < Math.abs(+a - +rk) ? b : a);
    out[k] = data[r][k];
  }
  return out;
}
function benchRows(st, pl, rk) {
  if (!S.bench?.metrics) return `<div class="muted small">Benchmark data not loaded.</div>`;
  const b = benchFor(pl, rk);
  return Object.entries(S.bench.metrics).map(([k, m]) => {
    const v = st[k], band = b[k];
    if (v == null || !band) return "";
    const [lo, med, hi] = band;
    const status = v < lo ? "low" : v > hi ? "high" : "ok";
    const good = status === "ok" || (m.better === true && status === "high") || (m.better === false && status === "low");
    const span = Math.max(hi * 1.5, v * 1.1, 1);
    const pct = (x) => Math.max(0, Math.min(100, (x / span) * 100));
    const note = status === "ok" ? "within the middle 50%" : status === "high" ? `above (${hi}${m.unit.trim()} is the 75th percentile)` : `below (${lo}${m.unit.trim()} is the 25th percentile)`;
    return `<div class="bench" title="Middle 50%: ${lo}–${hi}${esc(m.unit)}, median ${med}. You: ${v}${esc(m.unit)}, ${note}.">
      <div class="lab">${esc(m.label)}<div class="small muted">${lo}–${hi}${esc(m.unit)}</div></div>
      <div class="bar"><div class="band" style="left:${pct(lo)}%; width:${pct(hi) - pct(lo)}%"></div><div class="med" style="left:${pct(med)}%"></div><div class="mark ${good ? "good" : "bad"}" style="left:${pct(v)}%"></div></div>
      <div class="val" style="color:${good ? "var(--text)" : "var(--warn)"}">${v}${esc(m.unit)}</div></div>`;
  }).join("");
}

function renderReportBody() {
  const r = S.report, pid = S.reportTab, p = r.players[pid];
  if (!p) { $("#rBody").innerHTML = `<div class="card empty">No human players were recorded in this match.</div>`; return; }
  const st = p.stats, sc = p.score || {};
  const ai = r.ai?.[pid];
  const job = S.status?.ai_jobs?.[`${r.id}:${pid}`];
  const aiHtml = ai ? `<div class="ai">${md(ai.text)}</div>`
    : job === "running" ? `<div class="row muted"><span class="spin"></span> Claude is reviewing the match…</div>`
    : `<div class="muted small" style="margin-bottom:10px">Get a written summary from Claude based on this match${S.settings.ai_ready ? "" : " (set it up in Settings first)"}.</div>
       <button class="btn" id="btnAi" ${S.settings.ai_ready ? "" : "disabled"}>Write coaching summary</button>`;

  const sel = benchSel(r);
  const bench = benchRows(st, sel.playlist, sel.rank);

  const tips = (arr, cls) => arr.length ? arr.map((t) => `<div class="tip ${cls}"><div class="tt">${esc(t.title)}</div><div class="td">${esc(t.detail)}</div>
      ${t.times && t.times.length ? `<div class="times">${t.times.slice(0, 8).map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div>` : ""}</div>`).join("")
    : `<div class="muted small">Nothing stood out here.</div>`;

  const KIND = { goal_against: "Goal against", goal_for: "Goal", challenge: "50/50", whiff: "Missed touch", double_commit: "Double commit",
    double_commit_mate: "Double commit", shot: "Shot", save: "Shot stopped", rotation: "Rotation", kickoff: "Kickoff", demo: "Demoed" };
  const filt = S.playFilter || "all";
  const plays = (p.plays || []).filter((x) => filt === "all" || x.verdict === filt);
  const playsHtml = plays.map((x) => `<div class="tl"><div class="tc">${esc(x.clock)}</div><div class="ti v-${x.verdict}"></div>
      <div><span class="kind">${esc(KIND[x.kind] || x.kind)}</span>${esc(x.text)}</div></div>`).join("")
    || `<div class="muted small">Nothing in this filter.</div>`;
  const nBad = (p.plays || []).filter((x) => x.verdict === "bad").length, nGood = (p.plays || []).filter((x) => x.verdict === "good").length;

  const against = (r.goals || []).filter((g) => g.team !== p.team);
  const goalsHtml = against.map((g) => {
    const mine = g.defenders?.[p.name];
    const blamed = (g.blame || []).includes(p.name);
    return `<div class="goal ${blamed ? "blamed" : ""}"><div class="row" style="gap:8px"><b>${esc(g.clock)}</b><span class="muted small">scored by ${esc(g.scorer)}</span>
        <div class="spacer"></div>${blamed ? `<span class="chip warn">involved you</span>` : (g.blame || []).length ? `<span class="chip">${esc(g.blame.join(", "))}</span>` : `<span class="chip">no clear mistake</span>`}</div>
      <div style="margin-top:4px">${esc(g.cause)}</div>
      <div class="small muted" style="margin-top:4px">${Object.entries(g.defenders || {}).map(([n, d]) => `${esc(n)}: ${esc(d.where)}, ${d.boost} boost`).join(" · ")}</div></div>`;
  }).join("") || `<div class="muted small">No goals against. Nice.</div>`;

  const tm = p.teammate;
  const tmHtml = tm ? `<table class="params"><tr><th></th><th>You</th><th>${esc(tm.name)}</th></tr>${tm.rows.map((rw) => `<tr><td>${esc(rw[0])}</td><td>${esc(rw[1])}</td><td>${esc(rw[2])}</td></tr>`).join("")}</table>
      ${tm.note ? `<div class="small muted" style="margin-top:10px">${esc(tm.note)}</div>` : ""}` : `<div class="muted small">No teammate this match.</div>`;

  $("#rBody").innerHTML = `
    <div class="callout" style="margin-bottom:16px; font-weight:600">${esc(p.headline || "")}</div>
    <div class="statgrid" style="margin-bottom:16px">
      <div class="stat"><div class="k">Goals / Assists / Saves</div><div class="v">${sc.goals ?? "–"} / ${sc.assists ?? "–"} / ${sc.saves ?? "–"}</div></div>
      <div class="stat"><div class="k">50/50s won / lost</div><div class="v">${st.challenges_won ?? "–"} / ${st.challenges_lost ?? "–"}</div></div>
      <div class="stat"><div class="k">Touches <span class="muted">(team share)</span></div><div class="v">${st.touches} <span class="small muted">(${st.touch_share ?? "–"}%)</span></div></div>
      <div class="stat"><div class="k">Missed touches / Double commits</div><div class="v">${st.whiffs ?? "–"} / ${st.double_commits ?? "–"}</div></div>
    </div>
    <div class="grid g2" style="align-items:start">
      <div class="grid">
        <div class="card"><div class="card-h"><h2>Coach's notes</h2><span class="chip acc">Claude</span></div><div class="card-b">${aiHtml}</div></div>
        <div class="card"><div class="card-h"><h2>Areas to improve</h2><span class="small muted">times = match clock, check the replay</span></div><div class="card-b">${tips(p.tips.improve, "improve")}</div></div>
        <div class="card"><div class="card-h"><h2>What to think about next game</h2></div><div class="card-b"><ul class="cues">${p.tips.think_about.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></div></div>
        <div class="card"><div class="card-h"><h2>Strengths</h2></div><div class="card-b">${tips(p.tips.strengths, "strength")}</div></div>
        <div class="card"><div class="card-h"><h2>Goals against: what happened</h2></div><div class="card-b">${goalsHtml}</div></div>
      </div>
      <div class="grid">
        <div class="card"><div class="card-h"><h2>Play-by-play</h2>
          <div class="seg" id="segPlays"><button data-v="all">All</button><button data-v="bad">Costly (${nBad})</button><button data-v="good">Good (${nGood})</button></div></div>
          <div class="card-b timeline" style="max-height:560px; overflow-y:auto">${playsHtml}</div></div>
        <div class="card"><div class="card-h"><h2>You and your teammate</h2></div><div class="card-b">${tmHtml}</div></div>
        <div class="card"><div class="card-h" style="flex-wrap:wrap; gap:8px"><h2>You vs real players</h2><div class="spacer"></div>
            <select id="bPl" title="Playlist to compare with">${benchPlaylistOptions(sel.playlist)}</select>
            <select id="bRk" title="Rank to compare with">${benchRankOptions(sel.playlist, sel.rank)}</select></div>
          <div class="card-b"><div id="benchRows">${bench}</div>
            <div class="small muted" style="margin-top:10px">Green band = middle 50% of ${esc(benchLabel(sel))} players, tick = their median. ${S.bench?.recent?.[sel.playlist]?.[sel.rank]
              ? `Based on ${S.bench.samples[sel.playlist][sel.rank]} ${esc(benchLabel(sel))} players from ranked replays in the past year (ballchasing.com).`
              : `Source: ballchasing.com population stats, mostly from the 2020–21 seasons, so speeds run a bit lower than today's game.${sel.playlist.includes("v") ? " Up-to-date numbers: Settings → Rank benchmarks." : ""}`}
            ${sel.rank === "999" ? " Pro = verified pro and semi-pro players." : sel.rank === "19" && !S.bench?.recent?.[sel.playlist]?.["19"] ? " Grand Champion here = GC I–III and SSL together." : ""}</div></div></div>
      </div>
    </div>`;
  const onBench = () => {
    const pl = $("#bPl").value;
    let rk = $("#bRk").value;
    if (!S.bench?.data?.[pl]?.[rk]) rk = nearestRank(pl, rk);
    try { localStorage.setItem("benchSel", JSON.stringify({ playlist: pl, rank: rk })); } catch {}
    renderReportBody();
  };
  if ($("#bPl")) { $("#bPl").onchange = onBench; $("#bRk").onchange = onBench; }
  setSeg("segPlays", filt);
  $$("#segPlays button").forEach((btn) => btn.addEventListener("click", () => { S.playFilter = btn.dataset.v; renderReportBody(); }));
  const b = $("#btnAi");
  if (b) b.onclick = async () => {
    const res = await api.post(`reports/${r.id}/ai`, { pid });
    if (!res.ok) return toast(res.error, true);
    (S._aiWatch ||= new Set()).add(`${r.id}:${pid}`);
    S.status.ai_jobs = { ...(S.status.ai_jobs || {}), [`${r.id}:${pid}`]: "running" };
    renderReportBody();
  };
}
$("#btnBack").onclick = () => show("reports");
$("#btnDelRep").onclick = async () => {
  if (!S.report || !(await confirmBox("Delete this report?", "The recording and report are removed from this PC.", "Delete"))) return;
  await api.post(`reports/${S.report.id}/delete`);
  show("reports");
};

// ------------------------------------------------------------------ library
let libSet = "v5";
seg("segLib", (v) => { libSet = v; renderLibrary(); });
$("#libSearch").oninput = renderLibrary;
function renderLibrary() {
  const q = $("#libSearch").value.toLowerCase();
  const list = S.bots.filter((b) => b.set === libSet && (!q || b.name.toLowerCase().includes(q) || (b.description || "").toLowerCase().includes(q)));
  $("#lib").innerHTML = list.map((b) => `<div class="card bot">
    <div class="row" style="gap:8px"><div class="nm">${esc(b.name)}</div><div class="spacer"></div>
      ${b.recommended ? `<span class="chip good">Most human-like</span>` : ""}
      ${b.set === "v5" && b.rankable ? `<span class="chip acc">${b.kilobyte ? "Own ranks" : "Any rank"}</span>` : ""}
      ${b.ready ? "" : `<span class="chip bad">Needs repair</span>`}</div>
    ${b.skill ? `<div class="small"><span class="muted">Full strength:</span> <b>${esc(b.skill)}</b></div>` : ""}
    <div class="ds">${esc(b.recommended || b.description || "No description.")}</div>
    ${b.developer ? `<div class="small muted">by ${esc(b.developer)}</div>` : ""}
    <div class="tags">${(b.tags || []).map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>
  </div>`).join("") || `<div class="card empty">No bots match.</div>`;
}

// ------------------------------------------------------------------ settings
async function loadSettings() {
  S.settings = await api.get("settings");
  $("#setName").value = S.settings.my_name || "";
  $("#setKey").value = S.settings.api_key || "";
  $("#setAuto").checked = !!S.settings.auto_ai;
  $("#setEngine").value = S.settings.ai_engine || "claude_code";
  $("#setBcKey").value = S.settings.ballchasing_key || "";
  engineUi();
  refreshBc();
}
function engineUi() {
  const cc = $("#setEngine").value === "claude_code";
  $("#keyRow").style.display = cc ? "none" : "";
  const st = (S.settings && S.settings.claude_code) || {};
  $("#ccStatus").innerHTML = !cc ? ""
    : !st.installed ? `<span class="bad">Claude Code isn't installed on this PC.</span>`
    : st.logged_in ? `<span class="good">● Claude Code is signed in. Summaries count toward your Claude plan usage.</span>`
    : `<span class="bad">Claude Code isn't signed in.</span> <span class="muted">Open a terminal, run <code>claude</code>, then type <code>/login</code> and sign in with your Claude account. Come back and reopen Settings.</span>`;
}
$("#setEngine").onchange = engineUi;

// ------------------------------------------------------------------ GC division / SSL benchmark builder
async function refreshBc() {
  let st;
  try { st = await api.get("benchmarks/build"); } catch { return; }
  const cells = Object.entries(st.cells || {});
  const prog = cells.length ? `<div class="muted" style="margin-top:4px">${cells.map(([k, n]) => `${esc(k.replace("|", " ").replace("grand-champion-", "GC ").replace("supersonic-legend", "SSL"))}: ${n}`).join(" · ")}</div>` : "";
  $("#bcStatus").innerHTML = (st.running ? `<span class="spin"></span> ${esc(st.status || "Starting…")} · ${st.replays} replays read`
    : st.status ? esc(st.status) : st.has_key ? "Key saved. Click Build to start." : "") + prog;
  $("#btnBuildBc").disabled = !!st.running;
  if (st.running) { clearTimeout(S._bcT); S._bcT = setTimeout(refreshBc, 5000); }
  else if (S._bcWasRunning) { try { S.bench = await api.get("benchmarks"); } catch {} }
  S._bcWasRunning = !!st.running;
}
$("#btnSaveBc").onclick = async () => {
  await api.post("settings", { ballchasing_key: $("#setBcKey").value });
  await loadSettings(); refreshBc(); toast("ballchasing key saved.");
};
$("#btnBuildBc").onclick = async () => {
  const r = await api.post("benchmarks/build");
  toast(r.ok ? r.message : r.error, !r.ok); refreshBc();
};
$("#btnSaveSet").onclick = async () => {
  await api.post("settings", { my_name: $("#setName").value.trim(), api_key: $("#setKey").value, auto_ai: $("#setAuto").checked, ai_engine: $("#setEngine").value });
  await loadSettings();
  toast("Settings saved.");
};
function renderParams() {
  const rows = [22, 21, 19, 17, 15, 13, 10, 7, 4, 1].map((i) => {
    const p = S.params[i]; if (!p) return "";
    return `<tr><td>${esc(rankName(i))}</td><td>+${p.delay_ms} ms</td><td>${p.noise}</td><td>${p.lapse_rate}/s</td><td>${Math.round(p.jump_error * 100)}%</td></tr>`;
  }).join("");
  $("#paramTable").innerHTML = `<tr><th>Rank</th><th>Extra reaction time</th><th>Stick imprecision</th><th>Hesitations</th><th>Late jumps</th></tr>${rows}`;
}

// ------------------------------------------------------------------ boot
(async function boot() {
  S.modes = (await api.get("maps")).modes || [];
  try { S.bench = await api.get("benchmarks"); } catch { S.bench = null; }
  const rk = await api.get("ranks");
  S.ranks = rk.ranks; S.params = rk.params;
  $("#selRankAll").innerHTML = `<option value="">Choose a rank…</option>` + rankOptions(-1);
  renderParams();
  await loadSettings();
  loadSetup();
  const st = await loadSetup2();
  if (st && !st.ready) show("setup");     // first run: walk through what's missing
  refreshStatus();
  setInterval(refreshStatus, 2000);
  setInterval(() => api.post("ping"), 15000);
  for (let i = 0; i < 120; i++) {
    const b = await api.get("bots");
    if (b.loaded) { S.bots = b.bots || []; break; }
    await new Promise((r) => setTimeout(r, 1000));
  }
  ensureDefaults(); renderSlots(); renderLibrary();
})();
