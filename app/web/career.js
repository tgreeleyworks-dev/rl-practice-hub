// RL Practice Hub career hub: a full-screen, controller-friendly front end for app/career.py.
// Data: GET /api/career (the whole view), POST /api/career/<action>.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const api = {
  get: (p) => fetch("/api/" + p, { cache: "no-store" }).then((r) => r.json()),
  post: (p, b = {}) => fetch("/api/" + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json()),
};

// Inside Rocket League the BakkesMod plugin draws this page and adds window.rlph(msg): "show", "hide".
const inGame = () => typeof window.rlph === "function";
const toPlugin = (m) => { if (inGame()) window.rlph(m); };

const TABS = [["home", "CENTRAL"], ["inbox", "INBOX"], ["offers", "OFFERS"], ["team", "SQUAD"], ["schedule", "CALENDAR"], ["standings", "STANDINGS"], ["scene", "PRO SCENE"], ["careers", "CAREERS"]];
const START_CARDS = [
  { key: "hs", k: "THE LONG ROAD", n: "HIGH SCHOOL", p: "Make your school's varsity trio and win your league. Good seasons bring scholarship offers from colleges.",
    li: ["Fictional schools and leagues", "{BOTS}", "Two years, then college or the bubble"], f: "SLOWEST CLIMB · MOST STORY" },
  { key: "college", k: "ON SCHOLARSHIP", n: "COLLEGE", p: "Play a collegiate conference season. Stand out and bubble players start messaging you to team up.",
    li: ["Fictional universities and conferences", "{BOTS}", "Reach out to bubble players any time"], f: "BALANCED" },
  { key: "bubble", k: "STRAIGHT INTO IT", n: "THE BUBBLE", p: "No school, no team. Message real amateur players to build a trio, then grind the RLCS Opens until a pro org calls.",
    li: ["Real Open qualifiers and real amateur teams", "{BOTS}", "Pro offers come from your results"], f: "FASTEST · HARDEST" },
];

let V = null;              // the career view
let tab = "home";
let selOffer = null;
let selMail = null;
let readSent = false;      // inbox marked read for this visit
let busy = false;
let lastJson = "";
let dismissed = null;      // result already closed (per game)
let shownFor = null;       // in the game: result we already brought the hub up for
let friendName = "";       // the Add friend box on the Squad screen
let creating = false;      // the new-career screen, opened from Careers (cancel goes back)
const form = { name: "", region: "NA", team: "", start: "college", difficulty: "realistic" };
// bot ranks per start and difficulty (career.py _curve_y)
const BANDS = {
  realistic: { hs: "Champion III to GC2", college: "GC2 to GC3", bubble: "low to mid SSL" },
  hard: { hs: "Diamond III to Champion II", college: "Champion II to III", bubble: "GC1 to GC2" },
  normal: { hs: "Platinum III to Diamond II", college: "Diamond II to III", bubble: "Champion I to II" },
  easy: { hs: "Gold III to Platinum II", college: "Platinum II to III", bubble: "Diamond I to II" },
};
// same as career.py DIFFICULTIES (the new-career screen has no career data yet)
const DIFFS = [
  { key: "realistic", name: "REALISTIC", text: "High school C3-GC2, college GC2-GC3, bubble low-mid SSL, pros at full strength." },
  { key: "hard", name: "HARD", text: "High school D3-C2, college C2-C3, bubble GC1-GC2, pros GC3." },
  { key: "normal", name: "NORMAL", text: "High school P3-D2, college D2-D3, bubble C1-C2, pros C3." },
  { key: "easy", name: "EASY", text: "High school G3-P2, college P2-P3, bubble D1-D2, pros D3." },
];
const diffButtons = (cur, attr) => `<div class="diffs">${DIFFS.map((d) => `<button class="diff ${d.key === cur ? "on" : ""}" data-nav
  data-key="diff-${d.key}" ${attr}="${d.key}">${d.name}</button>`).join("")}</div>
  <div class="difftext">${esc((DIFFS.find((d) => d.key === cur) || DIFFS[0]).text)}</div>`;

// ------------------------------------------------------------------ data
async function load(force) {
  let v;
  try { v = await api.get("career"); } catch { return; }
  const j = JSON.stringify(v);
  if (!force && j === lastJson) return;
  lastJson = j; V = v;
  render();
}
setInterval(() => { if (!busy) load(); }, 2000);

async function act(what, body = {}, okMsg) {
  if (busy) return {};
  busy = true;
  let r = {};
  try { r = await api.post("career/" + what, body); } catch (e) { r = { ok: false, error: String(e) }; }
  busy = false;
  if (!r.ok && r.error) toast(r.error, true);
  else if (r.message || okMsg) toast(r.message || okMsg);
  await load(true);
  return r;
}

function toast(text, err) {
  $$(".toast").forEach((t) => t.remove());
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), err ? 6000 : 3500);
}

// ------------------------------------------------------------------ actions
async function play() {
  if (busy) return;
  if (V.rl !== "rlbot") {
    busy = true;
    toast("Starting Rocket League…");
    let r = await api.post("rl/start").catch(() => ({ ok: false, error: "The app isn't responding." }));
    if (r.needs_restart) {
      busy = false;
      if (!(await confirmBox("Restart Rocket League?", r.error, "RESTART"))) return;
      busy = true;
      r = await api.post("rl/start", { force: true });
    }
    if (!r.ok) { busy = false; return toast(r.error || "Couldn't start Rocket League.", true); }
    for (let i = 0; i < 180; i++) {
      await sleep(1000);
      const st = await api.get("status").catch(() => ({}));
      if (st.rl === "rlbot") break;
    }
    busy = false;
  }
  dismissed = null;
  const r = await act("play");
  if (r.ok) toPlugin("hide");          // in the game: get out of the way for the match
}

const advance = async () => {
  const r = await act("advance");
  if (r.event_done && V.last_event?.place) toast(`${V.last_event.name}: ${V.last_event.place}`);
};
const sim = () => act("sim", {}, "Series simulated.");
const backToGame = () => (inGame() ? toPlugin("hide") : api.post("career/hide"));

function confirmBox(title, text, yes) {
  return new Promise((done) => {
    $("#layer").innerHTML = `<div class="modal"><div class="sheet">
      <h2 style="font-size:40px">${esc(title)}</h2><p class="muted" style="font-size:17px;margin:0">${esc(text || "")}</p>
      <div class="actions"><button class="btn" data-nav data-key="m-yes">${esc(yes)}</button>
      <button class="btn ghost" data-nav data-key="m-no">CANCEL</button></div></div></div>`;
    const close = (v) => { $("#layer").innerHTML = ""; done(v); render(); };
    $('[data-key="m-yes"]').onclick = () => close(true);
    $('[data-key="m-no"]').onclick = () => close(false);
    $('[data-key="m-yes"]').focus();
  });
}

// ------------------------------------------------------------------ render
function render() {
  const keep = document.activeElement?.dataset?.key;
  if (!V) return;
  if (!V.exists || creating) renderNew();
  else renderCareer();
  renderModal();
  const el = keep && $(`[data-key="${CSS.escape(keep)}"]`);
  if (el) el.focus({ preventScroll: true });
  else if (padMode && !$("#layer .modal")) firstNav()?.focus();
  markPad();
}

function renderNew() {
  $("#top").hidden = true;
  $("#ticker").hidden = true;
  const regions = Object.entries(V.regions || {});
  if (document.activeElement && $("#main").contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;
  $("#main").innerHTML = `<div class="start">
    <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:40px;flex-wrap:wrap">
      <div style="display:flex;flex-direction:column;gap:8px">
        <div class="label" style="color:var(--cyan);font-size:14px;letter-spacing:2px">NEW CAREER</div>
        <h1>WHERE DOES YOUR STORY START?</h1>
      </div>
      <div class="fields">
        <label>GAMERTAG<input data-nav data-key="f-name" id="fName" maxlength="24" value="${esc(form.name)}" placeholder="Your name"></label>
        <label>REGION<select data-nav data-key="f-region" id="fRegion">${regions.map(([k, n]) => `<option value="${k}" ${k === form.region ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>
        <label>TEAM NAME (BUBBLE)<input data-nav data-key="f-team" id="fTeam" maxlength="28" value="${esc(form.team)}" placeholder="Team ${esc(form.name || "Name")}"></label>
      </div>
    </div>
    <div class="cards">${START_CARDS.map((c) => `
      <button class="card ${form.start === c.key ? "on" : ""}" data-nav data-key="start-${c.key}" data-start="${c.key}">
        <div class="k">${form.start === c.key ? "SELECTED · " : ""}${c.k}</div>
        <div class="n">${c.n}</div><p>${c.p}</p>
        <ul>${c.li.map((x) => `<li>${x === "{BOTS}" ? `Bots play at ${BANDS[form.difficulty][c.key]}` : x}</li>`).join("")}</ul>
        <div class="f">${c.f}</div>
      </button>`).join("")}
    </div>
    <div class="diffrow"><div class="label">DIFFICULTY</div>${diffButtons(form.difficulty, "data-diff")}</div>
    <div style="display:flex;align-items:center;gap:20px">
      <span class="credit">Pro teams and players: Liquipedia (CC-BY-SA). Schools are fictional.</span>
      <button class="btn big" style="margin-left:auto" data-nav data-key="f-go" id="fGo">START CAREER</button>
    </div></div>`;
  $("#fName").oninput = (e) => { form.name = e.target.value; };
  $("#fTeam").oninput = (e) => { form.team = e.target.value; };
  $("#fRegion").onchange = (e) => { form.region = e.target.value; };
  $$("[data-start]").forEach((b) => (b.onclick = () => { form.start = b.dataset.start; renderNew(); $(`[data-key="start-${form.start}"]`).focus(); }));
  $$("[data-diff]").forEach((b) => (b.onclick = () => { form.difficulty = b.dataset.diff; renderNew(); $(`[data-key="diff-${form.difficulty}"]`).focus(); }));
  $("#fGo").onclick = async () => {
    if (!form.name.trim()) { toast("Enter your gamertag first.", true); return $("#fName").focus(); }
    const r = await act("new", { name: form.name, region: form.region, start: form.start, team: form.team, difficulty: form.difficulty });
    if (r.ok) { tab = "home"; creating = false; render(); }
  };
  const cancel = V.exists ? `<button class="btn ghost" data-nav data-key="f-cancel" id="fCancel">CANCEL</button>` : "";
  if (cancel) { $("#fGo").insertAdjacentHTML("beforebegin", cancel); $("#fCancel").style.marginLeft = "auto"; $("#fGo").style.marginLeft = "0"; }
  if ($("#fCancel")) $("#fCancel").onclick = () => { creating = false; tab = "careers"; render(); };
  $("#hints").innerHTML = `<span><b>A</b> Select</span><span><b>◀ ▶</b> Change</span>${V.exists ? "<span><b>B</b> Cancel</span>" : ""}
    <button class="back" data-nav data-key="back-rl" onclick="backToGame()">BACK TO ROCKET LEAGUE</button>`;
}

const G = (k, label) => `<span class="glyph g-${k}">${label || k}</span>`;
const AV_COLORS = ["#FFC93C", "#4FA8FF", "#5FD36A", "#FF8A3D", "#B9A2FF", "#48C6FF", "#FF5C5C", "#E9EEF7"];
const avatar = (name) => {
  const n = String(name || "?");
  const ini = n.replace(/^Coach\s+/, "").replace(/[^A-Za-z0-9 ]/g, "").split(/\s+/).filter(Boolean).map((w) => w[0]).join("").slice(0, 2).toUpperCase() || "?";
  return `<span class="av" style="background:${AV_COLORS[crestHash(n) % AV_COLORS.length]}">${esc(ini)}</span>`;
};

function renderCareer() {
  if (document.activeElement?.id === "frName") return;     // don't wipe what's being typed
  $("#top").hidden = false;
  const offers = V.offers || [];
  const team = V.team || {};
  const [c1, c2] = CREST_COLORS[crestHash(team.name || "") % CREST_COLORS.length];
  document.documentElement.style.setProperty("--team", c1);
  document.documentElement.style.setProperty("--team2", c2);
  const sub = V.school ? `${esc(V.school.league)} · ${V.school.tier === "hs" ? "Varsity" : "College"} · Year ${V.school.year}`
    : `${esc(V.tier_name)} · ${esc(V.season.label)} · ${esc(V.player.region)}`;
  $("#club").innerHTML = `${team.name ? crest(team.name, 44) : ""}<div><b>${esc((team.name || "No team").toUpperCase())}</b><span>${sub}</span></div>`;
  const count = { inbox: V.unread || 0, offers: offers.length };
  $("#tabs").innerHTML = TABS.map(([k, n]) => `<button data-nav data-key="tab-${k}" data-tab="${k}" class="${tab === k ? "on" : ""}">${n}${count[k] ? ` <span class="count">${count[k]}</span>` : ""}</button>`).join("");
  $$("[data-tab]").forEach((b) => (b.onclick = () => { tab = b.dataset.tab; readSent = false; render(); }));
  const when = V.round ? `${esc(V.event?.name?.split(" · ").pop() || "")} · Week ${Math.min(V.round.n, V.round.of)} of ${V.round.of}` : esc(V.event?.name || "Off-season");
  const playing = V.game?.state === "playing" || V.game?.state === "loading";
  $("#who").innerHTML = `<div class="date"><b>${esc(V.calendar?.date || "")}</b><span>${when}</span></div>
    <button class="adv" data-nav data-key="adv" id="advBtn" ${playing ? "disabled" : ""}>${G("M", "☰")}<span>${V.series ? "MATCH DAY" : V.event ? "ADVANCE" : "DECIDE"}</span></button>`;
  $("#advBtn").onclick = () => topAdvance();
  const screens = { home: central, inbox: inboxScreen, team: squad, offers: offersScreen, schedule, standings, scene, careers: careersScreen };
  $("#main").innerHTML = (screens[tab] || central)();
  wire();
  if ($("#frName")) {
    $("#frName").oninput = (e) => { friendName = e.target.value; };
    $("#frName").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); addFriend(); } };
  }
  if (tab === "inbox" && V.unread && !readSent) { readSent = true; api.post("career/read"); }
  const items = (V.news || []).slice(0, 10);
  $("#ticker").hidden = !items.length;
  if (items.length) {
    const run = items.map((n) => `<span>${esc(n.text)}</span>`).join("");
    $("#ticker").innerHTML = `<div class="live">NEWS</div><div class="run">${run}${run}</div>`;
  }
  $("#hints").innerHTML = `<span>${G("A")}Select</span><span>${G("B")}Back</span><span>${G("LB")}${G("RB")}Tabs</span>
    ${V.series ? `<span>${G("Y")}Sim match</span><span>${G("M", "☰")}Play</span>` : V.event ? `<span>${G("M", "☰")}Advance</span>` : ""}
    <span class="credit">Pro data: Liquipedia (CC-BY-SA)</span>
    <button class="back" data-nav data-key="back-rl" data-act="hide">BACK TO ROCKET LEAGUE</button>`;
  $$("#hints [data-act]").forEach((b) => (b.onclick = () => backToGame()));
}

// the Advance button: on match day it takes you to the match; otherwise it moves the calendar on
function topAdvance() {
  if (V.game?.state === "playing" || V.game?.state === "loading") return;
  if (V.series) { tab = "home"; render(); $('[data-key="h-play"]')?.focus(); return; }
  if (V.event) return advance();
  tab = "offers"; render();
}

function addFriend() {
  const name = friendName.trim();
  if (!name) { toast("Enter your friend's Rocket League name.", true); return $("#frName")?.focus(); }
  act("friend_add", { name }).then((r) => { if (r.ok) { friendName = ""; render(); toast(`${name} is on your team.`); } });
}

// one handler for every data-act button
function wire() {
  $$("#main [data-act]").forEach((b) => {
    b.onclick = () => {
      const a = b.dataset.act, id = b.dataset.id;
      if (a === "play") play();
      else if (a === "sim") sim();
      else if (a === "advance") advance();
      else if (a === "game") backToGame();
      else if (a === "goto") { tab = id; render(); }
      else if (a === "offer") { selOffer = id; tab = "offers"; render(); }
      else if (a === "mail") { selMail = id; tab = "inbox"; render(); }
      else if (a === "mailoffer") { selOffer = id; tab = "offers"; render(); }
      else if (a === "accept") act("offer", { id, accept: true }).then((r) => { if (r.ok) { selOffer = null; tab = "home"; render(); toast("Done. Welcome to your new team."); } });
      else if (a === "decline") act("offer", { id, accept: false }).then(() => { selOffer = null; });
      else if (a === "reach") act("reach_out", { id });
      else if (a === "difficulty" && id !== V.difficulty) act("difficulty", { level: id }).then((r) => r.ok && toast("Difficulty changed. It applies from your next game."));
      else if (a === "fill") act("fill").then((r) => r.ok && toast(r.added?.length ? `${r.added.join(" and ")} joined your team.` : "Nobody answered your post yet."));
      else if (a === "friendadd") addFriend();
      else if (a === "friendhere") act("friend_here", { id, here: b.dataset.here === "1" });
      else if (a === "friendremove") {
        const f = (V.friends || []).find((x) => x.id === id) || {};
        confirmBox(`Remove ${f.name || "this friend"}?`, "They leave your team and their career stats go with them.", "REMOVE")
          .then((y) => y && act("friend_remove", { id }));
      } else if (a === "newcareer") { creating = true; Object.assign(form, { name: "", team: "", region: V.player?.region || form.region }); render(); }
      else if (a === "switch") act("switch", { id }).then((r) => { if (r.ok) { tab = "home"; selOffer = selMail = null; render(); toast("Career loaded."); } });
      else if (a === "restart") {
        const c = (V.careers || []).find((x) => x.id === id) || {};
        confirmBox("Start over?", `${c.name || "This career"} starts again from day one: same name, region, start and difficulty. Everything else is wiped.`, "START OVER")
          .then((y) => y && act("restart", { id }).then((r) => { if (r.ok) { tab = "home"; selOffer = selMail = null; render(); toast("A fresh start."); } }));
      } else if (a === "delcareer") {
        const c = (V.careers || []).find((x) => x.id === id) || {};
        confirmBox("Delete this career?", `${c.name || "This career"} (${c.tier_name || ""}, ${c.season || ""}) is deleted for good.`, "DELETE CAREER")
          .then((y) => y && act("delete", { id }).then((r) => { if (r.ok) toast("Career deleted."); }));
      }
    };
  });
}

const tierTag = () => `<span class="tag ${V.tier}">${esc(V.tier_name.toUpperCase())}</span>`;
const fmtGames = (games) => games.map((g) => `${g[0]}-${g[1]}${g[2] ? " OT" : ""}`).join(" · ");

function pips(s) {
  const need = Math.floor(s.bo / 2) + 1;
  let out = "";
  for (let i = 0; i < need; i++) out += `<span class="${i < s.wins ? "w" : ""}"></span>`;
  out += `<span style="background:none;width:10px"></span>`;
  for (let i = 0; i < need; i++) out += `<span class="${i < s.losses ? "l" : ""}"></span>`;
  return `<div class="series-pips" aria-label="Series ${s.wins}-${s.losses}">${out}</div>`;
}

function pathPanel() {
  const desc = {
    hs: V.school?.tier === "hs" ? esc(V.school.name) : "",
    college: V.school?.tier === "college" ? esc(V.school.name) : "",
    bubble: "RLCS Opens · " + esc(V.player.region),
    pro: V.tier === "pro" ? esc(V.team.name) : "Majors · Worlds",
  };
  const word = { done: "DONE", now: "NOW", next: "NEXT", later: "LATER", skipped: "SKIPPED" };
  const target = { hs: "College interest", college: "Bubble interest", bubble: "Pro scout interest", pro: "Top-team interest" }[V.tier];
  return `<section class="panel" aria-label="Your path">
    <div class="head"><h2>YOUR PATH</h2><div class="muted" style="font-size:14px">${target} <b style="color:var(--cyan)">${V.interest}%</b></div></div>
    <div class="path">${V.path.map((p) => `<div class="step ${p.state}"><div class="k">${word[p.state]}</div><div class="n">${esc(p.name)}</div><div class="d">${desc[p.key] || "&nbsp;"}</div></div>`).join("")}</div>
    <div class="bar"><div style="width:${V.interest}%"></div></div></section>`;
}

function statsRow() {
  const pl = V.player;
  const order = ["1st", "2nd", "3rd-4th", "3rd", "5th-8th", "9th-11th", "12th-14th", "15th-16th"];
  const best = (V.history || []).map((h) => h.place).filter((p) => order.includes(p)).sort((a, b) => order.indexOf(a) - order.indexOf(b))[0];
  return `<section class="stats" aria-label="Your form">
    <div class="stat"><div class="label">Rating</div><div class="v">${pl.rating.toLocaleString()}</div><div class="s">${esc(pl.rank)}</div></div>
    <div class="stat"><div class="label">Series</div><div class="v">${pl.series_won}–${pl.series_lost}</div><div class="s">won–lost</div></div>
    <div class="stat"><div class="label">Games</div><div class="v">${pl.wins}/${pl.games}</div><div class="s">${pl.stats.goals} goals · ${pl.stats.saves} saves</div></div>
    <div class="stat"><div class="label">Best</div><div class="v">${esc(best || "—")}</div><div class="s">${pl.titles.length} title${pl.titles.length === 1 ? "" : "s"}</div></div></section>`;
}

const OFFER_ICON = { pro: "PRO", bubble: "BBL", form: "BBL", teammate: "DM", college: "UNI", go_bubble: "GO" };
function offerRow(o, sel) {
  return `<button class="row ${sel ? "sel" : ""}" data-nav data-key="o-${o.id}" data-act="offer" data-id="${o.id}">
    <div class="ic ${o.kind}">${OFFER_ICON[o.kind] || "•"}</div>
    <div class="t"><b>${esc(o.title)}</b><span>${esc(o.text || "")}</span></div></button>`;
}

function newsKey(t) {
  if (/transfer|sign|joins|leaves|roster/i.test(t)) return ["SIGN", "var(--orange2)"];
  if (/ win |beat|lose to|finish/i.test(t)) return ["RESULT", "var(--cyan)"];
  return ["NEWS", "var(--dim)"];
}
const newsList = (items) => `<div class="news">${items.map((n) => { const [k, c] = newsKey(n.text); return `<div><span class="k" style="color:${c}">${k}</span><span>${esc(n.text)}</span></div>`; }).join("")}</div>`;

// ------------------------------------------------------------------ central hub
const ARENA = `<svg class="art" viewBox="0 0 740 650" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs>
  <linearGradient id="aSky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#14306E"/><stop offset=".55" stop-color="#0B1530"/><stop offset="1" stop-color="#070B14"/></linearGradient>
  <linearGradient id="aTurf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1B4A3A"/><stop offset="1" stop-color="#0A1A16"/></linearGradient>
  <linearGradient id="aBeam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#BFE4FF" stop-opacity=".35"/><stop offset="1" stop-color="#BFE4FF" stop-opacity="0"/></linearGradient>
  <linearGradient id="aFade" x1="0" y1="0" x2="0" y2="1"><stop offset=".3" stop-color="#070B14" stop-opacity="0"/><stop offset="1" stop-color="#070B14" stop-opacity=".92"/></linearGradient>
  <pattern id="aCrowd" width="9" height="7" patternUnits="userSpaceOnUse"><circle cx="2" cy="3" r="1.4" fill="#3B5694"/><circle cx="6.5" cy="5" r="1.2" fill="#2A3F70"/></pattern></defs>
  <rect width="740" height="650" fill="url(#aSky)"/><path d="M0 250 Q370 150 740 250 V330 H0 Z" fill="url(#aCrowd)" opacity=".9"/>
  <path d="M0 300 Q370 215 740 300 V340 H0Z" fill="#0D1A38"/><path d="M90 0 L220 330 H160 Z" fill="url(#aBeam)"/><path d="M650 0 L520 330 H580 Z" fill="url(#aBeam)"/>
  <circle cx="90" cy="10" r="14" fill="#E8F4FF"/><circle cx="650" cy="10" r="14" fill="#E8F4FF"/><path d="M-40 650 L170 330 H570 L780 650 Z" fill="url(#aTurf)"/>
  <path d="M170 330 H570 M370 330 V650 M60 500 H680" stroke="#4FA88A" stroke-opacity=".35" stroke-width="2" fill="none"/>
  <ellipse cx="370" cy="470" rx="120" ry="38" stroke="#4FA88A" stroke-opacity=".35" stroke-width="2" fill="none"/>
  <rect width="740" height="650" fill="url(#aFade)"/></svg>`;

const formDots = (f) => `<div class="form">${(f || []).map((x) => `<i class="${x === "W" ? "w" : "l"}">${x}</i>`).join("")}</div>`;
const stLine = (st) => !st ? "" : `${st.w}–${st.l}${st.pos ? ` · ${placeWord(st.pos)} in league` : ""}`;
const placeWord = (n) => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");

function heroTile() {
  const s = V.series, g = V.game || {}, team = V.team || {};
  const short = (team.players || []).length < 3;
  let stage, body;
  if (!V.event) {
    stage = `<span class="chip">DECISION</span>YOUR NEXT STEP`;
    body = `<div class="vsrow" style="grid-template-columns:1fr"><div class="vteam">${team.name ? crest(team.name, 120) : ""}
      <div class="n">PICK YOUR NEXT STEP</div><div class="r">Offers are waiting in your inbox.</div></div></div>
      <div class="mfoot"><button class="play" data-nav data-key="h-offers" data-act="goto" data-id="offers">${G("A")}<span>SEE OFFERS</span></button></div>`;
  } else if (!s) {
    const inEv = V.event.in_event;
    stage = `<span class="chip">${inEv ? "BETWEEN ROUNDS" : "WATCHING"}</span>${esc(V.event.name)}`;
    body = `<div class="vsrow" style="grid-template-columns:1fr"><div class="vteam">${team.name ? crest(team.name, 120) : ""}
      <div class="n">${inEv ? "NEXT MATCH NOT SET" : "NOT IN THIS EVENT"}</div>
      <div class="r">${inEv ? "Advance to play out the other series." : "Advance through it and get ready for the next one."}</div></div></div>
      <div class="mfoot"><button class="play" data-nav data-key="h-adv" data-act="advance">${G("M", "☰")}<span>ADVANCE</span></button>
      ${short && V.tier === "bubble" ? `<button class="simb" data-nav data-key="h-find" data-act="goto" data-id="offers">FIND TEAMMATES</button>` : ""}</div>`;
  } else {
    const opp = s.opponent || {};
    const live = g.state === "playing" && g.live;
    const label = /^Week \d+/.test(s.label) ? s.label.toUpperCase() : esc(s.label.toUpperCase());
    stage = live ? `<span class="chip live">LIVE</span>GAME ${g.game_no} · ${live.score[0]}–${live.score[1]}`
      : g.state === "loading" ? `<span class="chip live">LOADING</span>GAME ${s.game_no}`
      : `<span class="chip">${esc(label)}</span>BEST OF ${s.bo} · GAME ${s.game_no} · ${esc(V.event.name)}`;
    const series = s.games.length ? `Series ${s.wins}–${s.losses} · ${fmtGames(s.games)}` : "";
    body = `<div class="vsrow">
      <div class="vteam">${crest(team.name, 128)}<div class="n">${esc(team.name)}</div><div class="r">${stLine(s.you_st)}</div>${formDots(s.you_st?.form)}</div>
      <div class="vtxt">VS</div>
      <div class="vteam">${crest(opp.name, 128)}<div class="n">${esc(opp.name)}</div><div class="r">${stLine(s.opp_st)}</div>${formDots(s.opp_st?.form)}</div></div>
      <div class="mfoot">${g.state === "playing" || g.state === "loading"
        ? `<button class="play" data-nav data-key="h-game" data-act="game">${G("A")}<span>BACK TO GAME</span></button>`
        : `<button class="play" data-nav data-key="h-play" data-act="play" ${short ? "disabled" : ""}>${G("A")}<span>${s.game_no > 1 ? "PLAY GAME " + s.game_no : "PLAY MATCH"}</span></button>
           <button class="simb" data-nav data-key="h-sim" data-act="sim">${G("Y")}SIM</button>`}
        ${joining().length ? `<div class="joinnote"><b>${esc(joining().join(" and "))}</b> join${joining().length === 1 ? "s" : ""}: Home &gt; Rocket Plugin &gt; Join (your Radmin IP, port 7777), pick <b>BLUE</b></div>` : ""}
        <div class="mapnote">${short ? "You need two teammates: check Offers." : series ? esc(series) : `Map pool<b>${esc(V.event.maps?.[0] || "")}</b>`}
          ${!short ? `Bots: ${esc((opp.players || []).map((p) => p.rank).join(" · "))}` : ""}</div></div>`;
  }
  return `<section class="tile hero" aria-label="Next match">${ARENA}<div class="body"><div class="stage">${stage}</div>${body}</div></section>`;
}

function inboxTile() {
  const mails = (V.inbox || []).slice(0, 3);
  return `<section class="tile" aria-label="Inbox"><div class="th"><h3>INBOX</h3><em>${V.unread ? `${V.unread} unread` : "All read"}</em></div>
    ${mails.length ? mails.map((m) => mailRow(m)).join("") : `<div class="empty">No messages yet.</div>`}</section>`;
}
const mailRow = (m, sel) => `<button class="msg ${sel ? "sel" : ""}" data-nav data-key="mail-${m.id}" data-act="mail" data-id="${m.id}">
  <span class="dot ${m.read ? "read" : ""}"></span>${avatar(m.from)}<div style="min-width:0"><b>${esc(m.from)}<span class="role">${esc(m.role || "")}</span></b><p>${esc(m.text)}</p></div></button>`;

function objectivesTile() {
  const obs = V.objectives || [];
  const who = V.tier === "pro" ? "Org's goals" : V.tier === "bubble" ? "Team goals" : `${esc(V.coach || "Coach")}'s goals`;
  return `<section class="tile" aria-label="Objectives"><div class="th"><h3>OBJECTIVES</h3><em>${who}</em></div>
    ${obs.map((o) => `<div class="obj"><div class="t">${esc(o.text)}<span>${esc(o.value)}</span></div><div class="pbar"><i class="${o.state}" style="width:${Math.max(2, o.pct)}%"></i></div></div>`).join("")}</section>`;
}

const FIG_SKIN = ["#F2C9A6", "#E6B48E", "#B98563", "#8D5A3B", "#F5D6BA", "#6B4428"];
function figure(name, you) {
  const skin = FIG_SKIN[crestHash(name + "s") % FIG_SKIN.length];
  return `<svg class="fig" viewBox="0 0 70 62" aria-hidden="true"><circle cx="35" cy="20" r="14" fill="${skin}"/>
    <path d="M10 62 C12 42 24 36 35 36 C46 36 58 42 60 62Z" fill="${you ? "#FF6A1A" : "var(--team)"}"/><path d="M28 36 L35 46 L42 36" fill="none" stroke="${you ? "#FFD9C0" : "var(--team2)"}" stroke-width="3"/></svg>`;
}
const ROLES = ["STRIKER", "PLAYMAKER", "ANCHOR"];
function playerCards(big) {
  const ps = (V.team?.players || []).slice().sort((a, b) => (b.you ? 1 : 0) - (a.you ? 1 : 0));
  const cards = ps.map((p, i) => `<div class="pcard ${p.you ? "you" : ""}"><div class="ovr">${esc(p.rank)}<small>RANK</small></div>
    ${p.friend ? `<div class="fbadge ${p.here ? "" : "off"}">${p.here ? "FRIEND" : big ? "FRIEND · BOT TONIGHT" : "BOT"}</div>` : ""}
    ${figure(p.name, p.you || p.friend)}<div class="tagn">${esc(p.name)}</div><div class="role">${p.you ? "YOU · " : p.friend ? "FRIEND · " : ""}${ROLES[i % 3]}</div>
    ${big ? `<div class="meta">Rating ${p.rating}</div>` : ""}</div>`);
  while (cards.length < 3) cards.push(`<button class="pcard open" data-nav data-act="goto" data-id="offers">OPEN SPOT<br>Find a teammate</button>`);
  return cards.join("");
}
const squadTile = () => `<section class="tile" aria-label="Squad"><div class="th"><h3>SQUAD</h3><em>${esc(V.team?.name ? (V.school ? "Varsity trio" : "Your trio") : "No team")}</em></div>
  <div class="pcards">${playerCards(false)}</div></section>`;

function tableTile() {
  const ev = V.event;
  let rows = [], note = "", head = "STANDINGS";
  if (ev && ev.kind === "league") {
    rows = (ev.records || []).map((r) => ({ team: r.team, v: `${r.w}–${r.l}`, you: r.you }));
    note = "Top 4 make the finals";
  } else {
    rows = (V.standings || []).map((r) => ({ team: r.team, v: `${r.points}`, you: r.you }));
    head = "RLCS POINTS"; note = `${esc(V.player.region)} · top teams go to the Major`;
  }
  const mine = rows.findIndex((r) => r.you);
  let show = rows.slice(0, 5).map((r, i) => [i, r]);
  if (mine >= 5) show = [...rows.slice(0, 3).map((r, i) => [i, r]), [mine, rows[mine]]];
  const cutAt = ev?.kind === "league" ? 4 : null;
  return `<section class="tile" aria-label="Standings"><div class="th"><h3>${head}</h3><em>${note}</em></div>
    ${rows.length ? `<table class="mini">${show.map(([i, r]) => `<tr class="${r.you ? "me" : ""} ${cutAt && i === cutAt ? "cut" : ""}"><td class="p">${i + 1}</td>
      <td><div class="tn">${crest(r.team, 20)}<span>${esc(r.team)}</span></div></td><td class="v">${esc(r.v)}</td></tr>`).join("")}</table>` : `<div class="empty">No standings yet.</div>`}</section>`;
}

const central = () => `<div class="central">${heroTile()}${inboxTile()}${objectivesTile()}${squadTile()}${tableTile()}</div>`;

function inboxScreen() {
  const mails = V.inbox || [];
  const m = mails.find((x) => x.id === selMail) || mails[0];
  const offer = m?.offer && (V.offers || []).find((o) => o.id === m.offer);
  return `<div class="inbox">
    <section class="tile list" aria-label="Messages"><div class="th" style="padding-top:12px"><h3>INBOX</h3><em>${mails.length} messages</em></div>
      ${mails.length ? mails.map((x) => mailRow(x, m && x.id === m.id)).join("") : `<div class="empty">No messages yet.</div>`}</section>
    <section class="letter" aria-label="Message">${m ? `<div class="from">${avatar(m.from)}<div><b>${esc(m.from)}</b><span class="muted">${esc(m.role || "")}</span></div></div>
      <p>${esc(m.text)}</p>
      ${offer ? `<div class="actions"><button class="btn" data-nav data-key="mo-open" data-act="mailoffer" data-id="${offer.id}">VIEW OFFER</button></div>`
        : m.offer ? `<div class="muted">This offer has expired or was answered.</div>` : ""}` : `<div class="empty">Results, offers and your coach's notes land here.</div>`}</section></div>`;
}

const joining = () => (V.friends || []).filter((f) => f.here).map((f) => f.name);
function friendsPanel() {
  const fr = V.friends || [];
  const rows = fr.map((f) => `<div class="frow2">
      <div class="fn"><b>${esc(f.name)}</b><span class="muted">${esc(f.rank)} · ${f.games} game${f.games === 1 ? "" : "s"}, ${f.wins} won · ${f.stats?.goals || 0} goals</span></div>
      <div class="diffs">
        <button class="diff ${f.here ? "on" : ""}" data-nav data-key="fh-${f.id}" data-act="friendhere" data-id="${f.id}" data-here="1">PLAYING</button>
        <button class="diff ${f.here ? "" : "on"}" data-nav data-key="fb-${f.id}" data-act="friendhere" data-id="${f.id}" data-here="0">BOT FILLS IN</button>
      </div>
      <button class="btn small ghost danger" data-nav data-key="fr-${f.id}" data-act="friendremove" data-id="${f.id}">REMOVE</button></div>`).join("");
  const add = fr.length < (V.max_friends || 2) ? `<div class="frow2 addf">
      <input id="frName" data-nav data-key="fr-name" maxlength="24" placeholder="Friend's Rocket League name" value="${esc(friendName)}">
      <button class="btn small" data-nav data-key="fr-add" data-act="friendadd">ADD FRIEND</button></div>` : "";
  return `<section class="panel friends" aria-label="Friends"><div class="head"><h2>FRIENDS</h2>
      <span class="muted">Friends play your career matches with you: they join your hosted match through Rocket Plugin (your Radmin IP, port 7777) and take a teammate's spot.
      Use their exact Rocket League name so their stats count. When they can't play, a bot plays as them.</span></div>
      ${rows}${add}</section>`;
}

const squad = () => `<div class="col">
  <div class="squad">${playerCards(true)}</div>${friendsPanel()}${statsRow()}
  <section class="panel diffpanel" aria-label="Difficulty"><h2>DIFFICULTY</h2>${diffButtons(V.difficulty || "realistic", "data-act=\"difficulty\" data-id")}</section>
  ${pathPanel()}
  ${historyBlock()}</div>`;

function offersScreen() {
  const offers = V.offers || [];
  const o = offers.find((x) => x.id === selOffer) || offers[0];
  let detail = `<div class="empty">No offers right now. Win series, raise your rating, or reach out to players yourself.</div>`;
  if (o) {
    const title = o.team || o.school || o.title;
    const boxes = [];
    if (o.kind === "pro" || o.kind === "bubble") boxes.push(["Teammates", (o.mates || []).join(" · ")], ["Replaces", o.replaces_name], ["Team rating", o.rating]);
    if (o.kind === "college") boxes.push(["Tier", "College"], ["Starts", "Next split"], ["Bots", "Diamond – Champion"]);
    if (o.kind === "form" || o.kind === "teammate") boxes.push(["Tier", "The Bubble"], ["Events", "RLCS Opens"], ["Your team", V.tier === "bubble" ? V.team.name : "New team"]);
    if (o.kind === "go_bubble") boxes.push(["Tier", "The Bubble"], ["Events", "RLCS Opens"], ["Team", "Build your own"]);
    const leaving = V.team?.name && !["teammate"].includes(o.kind) ? `<div class="box" style="font-size:14px;color:#B5BFD4;line-height:1.5">Accepting means you leave <b style="display:inline;color:var(--text)">${esc(V.team.name)}</b>.</div>` : "";
    detail = `<div class="label" style="color:var(--orange2)">${esc({ pro: "PRO OFFER", bubble: "BUBBLE TEAM", form: "TEAM UP", teammate: "REPLY", college: "SCHOLARSHIP", go_bubble: "NEXT STEP" }[o.kind] || "OFFER")}</div>
      <div class="big">${esc(title)}</div><p>${esc(o.text || "")}</p>
      <div class="boxes">${boxes.map(([k, v]) => `<div class="box"><div class="label">${esc(k)}</div><b>${esc(v)}</b></div>`).join("")}</div>
      ${leaving}
      <div class="actions" style="margin-top:auto">
        <button class="btn" data-nav data-key="d-accept" data-act="accept" data-id="${o.id}">ACCEPT</button>
        <button class="btn ghost" data-nav data-key="d-decline" data-act="decline" data-id="${o.id}">DECLINE</button></div>`;
  }
  const out = V.outreach || { candidates: [], sent: [] };
  const state = { pending: ["Waiting", "var(--dim)"], yes: ["Said yes", "var(--green)"], no: ["Passed", "var(--faint)"] };
  const reach = V.tier === "hs"
    ? `<div class="empty">Bubble players won't team with a high schooler. Get to college or graduate first.</div>`
    : out.candidates.map((p) => `<div class="row" style="padding:10px 12px;background:var(--panel2)">
        <div class="t"><b>${esc(p.name)}</b><span>Free agent · ${esc(p.rank)}</span></div>
        ${p.asked ? `<span class="faint" style="font-size:12px">Messaged</span>` : `<button class="btn small" data-nav data-key="r-${esc(p.id)}" data-act="reach" data-id="${esc(p.id)}">Message</button>`}</div>`).join("");
  return `<div class="grid-offers">
    <section class="col" style="gap:12px" aria-label="Offers"><h2>OFFERS</h2>
      ${offers.length ? offers.map((x) => offerRow(x, o && x.id === o.id)).join("") : `<div class="empty">None on the table.</div>`}
      ${out.sent.length ? `<div class="label" style="margin-top:10px">Messages sent</div>${out.sent.slice().reverse().map((s) => `<div class="row" style="background:var(--panel)"><div class="t"><b>${esc(s.name)}</b></div><span style="font-size:13px;color:${state[s.state][1]}">${state[s.state][0]}</span></div>`).join("")}` : ""}
    </section>
    <section class="detail" aria-label="Offer">${detail}</section>
    <section class="panel" aria-label="Reach out" style="overflow:auto">
      <div><h2>REACH OUT</h2><div class="muted" style="font-size:13px;margin-top:4px">Unsigned ${esc(V.player.region)} players near your level. Better results, better replies. Replies come after your next event.</div></div>
      ${out.can_fill ? `<button class="btn small" style="background:var(--cyan);color:#06121C" data-nav data-key="r-fill" data-act="fill">POST LFT: FILL MY TEAM NOW</button>` : ""}
      ${reach}
    </section></div>`;
}

function schedule() {
  const ev = V.event;
  let left;
  if (V.school) {
    left = `<div class="sched">${[1, 2].map((sp) => { const st = sp < V.school.split ? "done" : sp === V.school.split ? "live" : ""; return `<div class="${st}"><b>${sp === 1 ? "Fall" : "Spring"} Split</b><span class="muted">${esc(V.school.league)}</span><span style="margin-left:auto" class="label">${st === "live" ? "NOW" : st === "done" ? "DONE" : "NEXT"}</span></div>`; }).join("")}
      <div><b>Year ${V.school.year} of ${V.school.years}</b><span class="muted">${esc(V.school.name)}</span></div></div>`;
  } else {
    left = `<div class="sched">${V.season.schedule.map((e) => `<div class="${e.state}"><b>${esc(e.name)}</b><span style="margin-left:auto" class="label">${e.state === "live" ? "NOW" : e.state === "done" ? "DONE" : e.kind.toUpperCase()}</span></div>`).join("")}</div>`;
  }
  const ms = (ev?.matches || []).slice(-16).reverse();
  const mrow = (m) => {
    const w1 = m.games.filter((g) => g[0] > g[1]).length, w2 = m.games.length - w1;
    return `<div class="m ${m.you ? "you" : ""}"><span class="${m.winner === m.t1 ? "w" : ""}">${esc(m.t1)}</span>
      <span class="sc">${m.winner || m.games.length ? `${w1}-${w2}` : "vs"}</span><span class="r ${m.winner === m.t2 ? "w" : ""}">${esc(m.t2)}</span></div>`;
  };
  return `<div class="two">
    <section class="panel"><h2>${V.school ? "SCHOOL YEAR" : esc(V.season.label)}</h2>${left}</section>
    <section class="panel"><div class="head"><h2>${esc(ev?.name || "NO EVENT")}</h2><span class="muted">${esc(ev?.stage || "")}</span></div>
      ${ms.length ? ms.map(mrow).join("") : `<div class="empty">No matches yet.</div>`}</section></div>`;
}

function historyBlock() {
  const hist = (V.history || []).slice().reverse();
  return `<div class="two">
      <section class="panel"><h2>CAREER HISTORY</h2>${hist.length ? `<table><tr><th>Season</th><th>Event</th><th>Team</th><th class="num">Place</th></tr>
        ${hist.map((h) => `<tr><td>${h.season}</td><td>${esc(h.event)}</td><td>${esc(h.team)}</td><td class="num">${esc(h.place)}</td></tr>`).join("")}</table>` : `<div class="empty">Your story starts now.</div>`}</section>
      <section class="panel"><h2>TITLES</h2>${V.player.titles.length ? V.player.titles.map((x) => `<div class="row" style="background:var(--panel2)"><div class="ic pro">WIN</div><div class="t"><b>${esc(x)}</b></div></div>`).join("") : `<div class="empty">None yet.</div>`}
        <div style="margin-top:auto"><button class="btn small" data-nav data-key="t-careers" data-act="goto" data-id="careers">CAREERS: NEW, LOAD, START OVER</button></div></section>
    </div>`;
}

// every career on this PC: load one, start one over, delete one, or start a new one
function careersScreen() {
  const list = V.careers || [];
  const card = (c) => `<section class="panel ccard ${c.active ? "on" : ""}">
      <div class="head"><h2>${esc(c.name.toUpperCase())}</h2>${c.active ? `<span class="tag pro">PLAYING</span>` : ""}</div>
      <div class="cteam">${c.team ? crest(c.team, 34) : ""}<b>${esc(c.team || "No team")}</b></div>
      <div class="cmeta"><span>${esc(c.tier_name)}</span><span>${esc(c.season)}</span><span>${esc(c.region)}</span><span>${esc(c.difficulty)}</span></div>
      <div class="cmeta"><span>Series ${esc(c.record)}</span><span>${c.titles} title${c.titles === 1 ? "" : "s"}</span><span class="faint">Played ${esc((c.updated || "").replace("T", " ").slice(0, 16))}</span></div>
      <div class="actions">
        ${c.active ? `<button class="btn small" data-nav data-key="c-go-${c.id}" data-act="goto" data-id="home">CONTINUE</button>`
                   : `<button class="btn small" data-nav data-key="c-load-${c.id}" data-act="switch" data-id="${c.id}">LOAD</button>`}
        <button class="btn small ghost" data-nav data-key="c-re-${c.id}" data-act="restart" data-id="${c.id}">START OVER</button>
        <button class="btn small ghost danger" data-nav data-key="c-del-${c.id}" data-act="delcareer" data-id="${c.id}">DELETE</button>
      </div></section>`;
  return `<div class="careers">
      ${list.map(card).join("")}
      <button class="panel ccard newc" data-nav data-key="c-new" data-act="newcareer"><span class="plus">+</span><b>NEW CAREER</b>
        <span class="muted">Another player, start or difficulty. Your other careers are kept.</span></button>
    </div>`;
}

function standings() {
  const ev = V.event;
  const recs = ev?.records || [];
  return `<div class="two">
    <section class="panel"><h2>${esc(ev?.name || "EVENT")}</h2>
      ${recs.length ? `<table><tr><th>#</th><th>Team</th><th class="num">W</th><th class="num">L</th></tr>
      ${recs.map((r, i) => `<tr class="${r.you ? "you" : ""}"><td>${i + 1}</td><td>${esc(r.team)}</td><td class="num">${r.w}</td><td class="num">${r.l}</td></tr>`).join("")}</table>` : `<div class="empty">No standings yet.</div>`}</section>
    <section class="panel"><div class="head"><h2>${esc(V.season.label)} · ${esc(V.player.region)} POINTS</h2><span class="credit">Liquipedia</span></div>
      <table><tr><th>#</th><th>Team</th><th class="num">Pts</th><th class="num">Rating</th></tr>
      ${V.standings.map((r, i) => `<tr class="${r.you ? "you" : ""}"><td>${i + 1}</td><td>${esc(r.team)}</td><td class="num">${r.points}</td><td class="num">${r.rating}</td></tr>`).join("")}</table></section></div>`;
}

function scene() {
  return `<div class="two">
    <section class="panel"><h2>LATEST</h2>${newsList((V.news || []).slice(0, 30))}</section>
    <section class="panel"><h2>LAST EVENT</h2>${V.last_event ? `<div class="muted">${esc(V.last_event.name)}${V.last_event.place ? " · you: " + esc(V.last_event.place) : ""}</div>
      ${(V.last_event.matches || []).slice().reverse().map((m) => { const w1 = m.games.filter((g) => g[0] > g[1]).length; return `<div class="m"><span class="${m.winner === m.t1 ? "w" : ""}">${esc(m.t1)}</span><span class="sc">${w1}-${m.games.length - w1}</span><span class="r ${m.winner === m.t2 ? "w" : ""}">${esc(m.t2)}</span></div>`; }).join("")}` : `<div class="empty">Nothing finished yet.</div>`}
      <div class="credit" style="margin-top:auto">Real teams, players and results from Liquipedia (liquipedia.net/rocketleague), CC-BY-SA 3.0. Not affiliated with Psyonix, Epic Games or the RLCS.</div></section></div>`;
}

// result screen after a game you played
function renderModal() {
  const g = V?.game;
  if ($("#layer .modal [data-key='m-yes']")) return;     // a confirm box is open
  if (!g || g.state !== "finished" || !g.result || !g.score || dismissed === JSON.stringify(g.score) + g.game_no) {
    $("#layer").innerHTML = ""; return;
  }
  const key = JSON.stringify(g.score) + g.game_no;
  if (inGame() && shownFor !== key) { shownFor = key; toPlugin("show"); }   // the match is over: back to the hub
  const won = g.score[0] > g.score[1];
  const s = V.series;
  const more = g.result.ok && !g.result.series_over && s;
  const bad = !g.result.ok;
  $("#layer").innerHTML = `<div class="modal"><div class="sheet">
    <div class="label">${esc(g.opponent || "")} · GAME ${g.game_no || ""}</div>
    <div class="res ${won ? "win" : "loss"}">${bad ? "NO RESULT" : won ? "VICTORY" : "DEFEAT"}</div>
    <div class="score">${g.score[0]} – ${g.score[1]}</div>
    <div class="muted">${bad ? esc(g.result.error) : more ? `Series ${s.wins}-${s.losses}` : g.result.series_over ? "Series over" : ""}</div>
    <div class="actions">${more ? `<button class="btn big" data-nav data-key="m-next" id="mNext">NEXT GAME</button>` : ""}
      <button class="btn ${more ? "ghost" : "big"}" data-nav data-key="m-close" id="mClose">CONTINUE</button></div></div></div>`;
  const close = () => { dismissed = JSON.stringify(g.score) + g.game_no; api.post("career/dismiss"); $("#layer").innerHTML = ""; render(); };
  $("#mClose").onclick = close;
  if ($("#mNext")) $("#mNext").onclick = () => { close(); play(); };
  ($("#mNext") || $("#mClose")).focus();
}

// ------------------------------------------------------------------ controller + keyboard
let padMode = false;
const navEls = () => $$("[data-nav]").filter((e) => {
  if (e.disabled) return false;
  const modal = $("#layer .modal");
  if (modal && !modal.contains(e)) return false;
  const r = e.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && !e.closest("[hidden]");
});
const firstNav = () => navEls().find((e) => $("#main").contains(e) || $("#layer").contains(e));

function move(dir) {
  padMode = true;
  const els = navEls();
  const cur = document.activeElement;
  if (!els.includes(cur)) return (firstNav() || els[0])?.focus();
  const a = cur.getBoundingClientRect();
  const ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best = null, bestD = Infinity;
  for (const e of els) {
    if (e === cur) continue;
    // sideways moves stay in their area: the tab bar is reached with Up (or LB / RB)
    if ((dir === "left" || dir === "right") && !!e.closest("#top") !== !!cur.closest("#top")) continue;
    const b = e.getBoundingClientRect();
    const bx = b.left + b.width / 2, by = b.top + b.height / 2;
    const dx = bx - ax, dy = by - ay;
    const along = { left: -dx, right: dx, up: -dy, down: dy }[dir];
    if (along <= 4) continue;
    const horiz = dir === "left" || dir === "right";
    // items that share the row (or column) win: no sideways penalty for them
    const overlap = horiz ? Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) : Math.min(a.right, b.right) - Math.max(a.left, b.left);
    const across = overlap > 0 ? 0 : (horiz ? Math.abs(dy) : Math.abs(dx));
    const d = along + across * 3 + (overlap > 0 ? 0 : 400);
    if (d < bestD) { bestD = d; best = e; }
  }
  if (best) { best.focus(); best.scrollIntoView({ block: "nearest" }); }
}

function press() {
  const el = document.activeElement;
  if (el && el.matches("[data-nav]") && el.tagName !== "SELECT") el.click();
}

function back() {
  if ($("#layer .modal")) {
    const no = $('[data-key="m-no"]') || $("#mClose");
    return no?.click();
  }
  if (creating && V?.exists) { creating = false; tab = "careers"; return render(); }
  if (V?.exists && tab !== "home") { tab = "home"; return render(); }
  if (inGame()) { location.href = "/game.html"; return; }    // the in-game front menu
  backToGame();
}

function cycleTab(d) {
  if (!V?.exists || creating) return;
  const i = TABS.findIndex(([k]) => k === tab);
  tab = TABS[(i + d + TABS.length) % TABS.length][0];
  render();
  $(`[data-key="tab-${tab}"]`)?.focus();
}

function stepSelect(d) {
  const el = document.activeElement;
  if (el?.tagName !== "SELECT") return false;
  el.selectedIndex = Math.max(0, Math.min(el.options.length - 1, el.selectedIndex + d));
  el.dispatchEvent(new Event("change"));
  return true;
}

document.addEventListener("keydown", (e) => {
  const typing = document.activeElement?.tagName === "INPUT";
  const dirs = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
  if (dirs[e.key] && !(typing && (e.key === "ArrowLeft" || e.key === "ArrowRight"))) {
    if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && stepSelect(e.key === "ArrowLeft" ? -1 : 1)) return e.preventDefault();
    if (document.activeElement?.tagName === "SELECT" && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); return move(dirs[e.key]); }
    e.preventDefault(); return move(dirs[e.key]);
  }
  if (e.key === "Escape") { e.preventDefault(); return back(); }
  if (!typing && (e.key === "PageUp" || e.key === "q")) return cycleTab(-1);
  if (!typing && (e.key === "PageDown" || e.key === "e")) return cycleTab(1);
});
document.addEventListener("mousemove", () => { padMode = false; $$(".pad-focus").forEach((x) => x.classList.remove("pad-focus")); });
// The controller highlight is set by hand after every move: the page drawn in the game is never the
// focused window, so focus events (and :focus-visible) don't fire there.
function markPad() {
  const el = padMode && document.activeElement?.matches?.("[data-nav]") ? document.activeElement : null;
  $$(".pad-focus").forEach((x) => x !== el && x.classList.remove("pad-focus"));
  el?.classList.add("pad-focus");
}
document.addEventListener("focusin", markPad);
document.addEventListener("focusout", () => setTimeout(markPad));

// gamepad: A select, B back, X -, Y sim, LB/RB tabs, Start play, d-pad / left stick move
const held = {};
let stickAt = 0;
// in the game the plugin reads the controller and sends its buttons here
window.rlphPad = (b) => {
  padMode = true;
  ({ a: press, b: back, y: () => V?.series && sim(), lb: () => cycleTab(-1), rb: () => cycleTab(1),
     start: () => (V?.series ? play() : V?.event && advance()), up: () => move("up"), down: () => move("down"),
     left: () => stepSelect(-1) || move("left"), right: () => stepSelect(1) || move("right") })[b]?.();
  markPad();
  setTimeout(markPad, 50);   // after any re-render the action caused
};
window.rlphShown = () => load(true);

function poll(t) {
  const pads = !inGame() && navigator.getGamepads ? [...navigator.getGamepads()].filter(Boolean) : [];
  for (const p of pads) {
    const btn = (i) => p.buttons[i]?.pressed;
    const edge = (i, fn) => { const on = btn(i); if (on && !held[p.index + ":" + i]) { padMode = true; fn(); } held[p.index + ":" + i] = on; };
    edge(0, press);
    edge(1, back);
    edge(3, () => V?.series && sim());
    edge(4, () => cycleTab(-1));
    edge(5, () => cycleTab(1));
    edge(9, () => (V?.series ? play() : V?.event && advance()));
    edge(12, () => move("up"));
    edge(13, () => move("down"));
    edge(14, () => stepSelect(-1) || move("left"));
    edge(15, () => stepSelect(1) || move("right"));
    const [x, y] = [p.axes[0] || 0, p.axes[1] || 0];
    if (Math.max(Math.abs(x), Math.abs(y)) > 0.6 && t - stickAt > 220) {
      stickAt = t;
      if (Math.abs(x) > Math.abs(y)) { if (!stepSelect(x < 0 ? -1 : 1)) move(x < 0 ? "left" : "right"); }
      else move(y < 0 ? "up" : "down");
    }
  }
  requestAnimationFrame(poll);
}
requestAnimationFrame(poll);

load(true);
