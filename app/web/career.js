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

const TABS = [["home", "HOME"], ["schedule", "SCHEDULE"], ["team", "MY TEAM"], ["offers", "OFFERS"], ["standings", "STANDINGS"], ["scene", "PRO SCENE"]];
const START_CARDS = [
  { key: "hs", k: "THE LONG ROAD", n: "HIGH SCHOOL", p: "Make your school's varsity trio and win your league. Good seasons bring scholarship offers from colleges.",
    li: ["Fictional schools and leagues", "Bots start around Gold to Platinum", "Two years, then college or the bubble"], f: "SLOWEST CLIMB · MOST STORY" },
  { key: "college", k: "ON SCHOLARSHIP", n: "COLLEGE", p: "Play a collegiate conference season. Stand out and bubble players start messaging you to team up.",
    li: ["Fictional universities and conferences", "Bots start around Diamond to Champion", "Reach out to bubble players any time"], f: "BALANCED" },
  { key: "bubble", k: "STRAIGHT INTO IT", n: "THE BUBBLE", p: "No school, no team. Message real amateur players to build a trio, then grind the RLCS Opens until a pro org calls.",
    li: ["Real Open qualifiers and real amateur teams", "Bots start around Champion to Grand Champ", "Pro offers come from your results"], f: "FASTEST · HARDEST" },
];

let V = null;              // the career view
let tab = "home";
let selOffer = null;
let busy = false;
let lastJson = "";
let dismissed = null;      // result already closed (per game)
let shownFor = null;       // in the game: result we already brought the hub up for
const form = { name: "", region: "NA", team: "", start: "college" };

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
  if (!V.exists) renderNew();
  else renderCareer();
  renderModal();
  const el = keep && $(`[data-key="${CSS.escape(keep)}"]`);
  if (el) el.focus({ preventScroll: true });
  else if (padMode && !$("#layer .modal")) firstNav()?.focus();
}

function renderNew() {
  $("#top").hidden = true;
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
        <ul>${c.li.map((x) => `<li>${x}</li>`).join("")}</ul>
        <div class="f">${c.f}</div>
      </button>`).join("")}
    </div>
    <div style="display:flex;align-items:center;gap:20px">
      <span class="credit">Pro teams and players: Liquipedia (CC-BY-SA). Schools are fictional.</span>
      <button class="btn big" style="margin-left:auto" data-nav data-key="f-go" id="fGo">START CAREER</button>
    </div></div>`;
  $("#fName").oninput = (e) => { form.name = e.target.value; };
  $("#fTeam").oninput = (e) => { form.team = e.target.value; };
  $("#fRegion").onchange = (e) => { form.region = e.target.value; };
  $$("[data-start]").forEach((b) => (b.onclick = () => { form.start = b.dataset.start; renderNew(); $(`[data-key="start-${form.start}"]`).focus(); }));
  $("#fGo").onclick = async () => {
    if (!form.name.trim()) { toast("Enter your gamertag first.", true); return $("#fName").focus(); }
    const r = await act("new", { name: form.name, region: form.region, start: form.start, team: form.team });
    if (r.ok) tab = "home";
  };
  $("#hints").innerHTML = `<span><b>A</b> Select</span><span><b>◀ ▶</b> Change</span>
    <button class="back" data-nav data-key="back-rl" onclick="backToGame()">BACK TO ROCKET LEAGUE</button>`;
}

function renderCareer() {
  $("#top").hidden = false;
  const offers = V.offers || [];
  $("#tabs").innerHTML = TABS.map(([k, n]) => `<button data-nav data-key="tab-${k}" data-tab="${k}" class="${tab === k ? "on" : ""}">${n}${k === "offers" && offers.length ? ` <span class="count">${offers.length}</span>` : ""}</button>`).join("");
  $$("[data-tab]").forEach((b) => (b.onclick = () => { tab = b.dataset.tab; render(); }));
  const initials = (V.player.name || "?").replace(/[^A-Za-z0-9]/g, "").slice(0, 2).toUpperCase() || "?";
  const evName = V.event?.name || (V.school ? V.school.name : "Choose your next step");
  const top = V.school ? `${V.school.tier === "hs" ? "HIGH SCHOOL" : "COLLEGE"} · YEAR ${V.school.year}` : `${esc(V.season.label)} · ${esc(V.player.region)}`;
  $("#who").innerHTML = `<div><div class="label">${top}</div><div class="ev">${esc(evName)}</div></div><div class="avatar" title="${esc(V.player.name)}">${esc(initials)}</div>`;
  const screens = { home, schedule, team, offers: offersScreen, standings, scene };
  $("#main").innerHTML = screens[tab]();
  wire();
  $("#hints").innerHTML = `<span><b>A</b> Select</span><span><b>B</b> Back</span><span><b>LB / RB</b> Tabs</span>
    ${V.series ? "<span><b>Y</b> Sim series</span><span><b>START</b> Play</span>" : ""}
    <span class="credit">Pro data: Liquipedia (CC-BY-SA)</span>
    <button class="back" data-nav data-key="back-rl" data-act="hide">BACK TO ROCKET LEAGUE</button>`;
  $$("#hints [data-act]").forEach((b) => (b.onclick = () => backToGame()));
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
      else if (a === "accept") act("offer", { id, accept: true }).then((r) => { if (r.ok) { selOffer = null; tab = "home"; render(); toast("Done. Welcome to your new team."); } });
      else if (a === "decline") act("offer", { id, accept: false }).then(() => { selOffer = null; });
      else if (a === "reach") act("reach_out", { id });
      else if (a === "fill") act("fill").then((r) => r.ok && toast(r.added?.length ? `${r.added.join(" and ")} joined your team.` : "Nobody answered your post yet."));
      else if (a === "retire") confirmBox("Start a new career?", "This career is deleted for good.", "DELETE CAREER").then((y) => y && act("delete").then(() => { tab = "home"; }));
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

function matchCard() {
  const s = V.series, g = V.game || {};
  const team = V.team;
  const mates = (team.players || []).map((p) => esc(p.name)).join(" · ");
  if (!V.event) {
    return `<section class="match"><div class="tagrow">${tierTag()}<span>DECISION TIME</span></div>
      <div class="versus"><div class="side"><div class="name">PICK YOUR NEXT STEP</div><div class="muted">Your offers are waiting.</div></div></div>
      <div class="actions"><button class="btn big" data-nav data-key="h-offers" data-act="goto" data-id="offers">SEE OFFERS</button></div></section>`;
  }
  if (!s) {
    const inEv = V.event.in_event;
    const short = (team.players || []).length < 3;
    return `<section class="match"><div class="tagrow">${tierTag()}<span>${esc(V.event.name)}</span></div>
      <div class="versus"><div class="side"><div class="name">${inEv ? "BETWEEN ROUNDS" : "NOT IN THIS EVENT"}</div>
      <div class="muted">${inEv ? "Simulate the other series to reach your next match." : "You didn't make it into this one. Simulate it and get ready for the next."}</div></div></div>
      <div class="actions"><button class="btn big" data-nav data-key="h-adv" data-act="advance">CONTINUE</button>
      ${short && V.tier === "bubble" ? `<button class="btn ghost" data-nav data-key="h-find" data-act="goto" data-id="offers">FIND TEAMMATES</button>` : ""}</div></section>`;
  }
  const opp = s.opponent;
  const live = g.state === "playing" && g.live;
  const status = g.state === "loading" ? "LOADING THE MATCH…" : live ? `LIVE · GAME ${g.game_no} · ${live.score[0]}-${live.score[1]}` :
    `${esc(s.label)} · BEST OF ${s.bo} · GAME ${s.game_no}`;
  const short = (team.players || []).length < 3;
  return `<section class="match" aria-label="Next match">
    <div class="tagrow">${tierTag()}<span>${status}</span><span class="faint">${esc(V.event.name)}</span></div>
    <div class="versus">
      <div class="side"><div class="name">${esc(team.name)}</div><div class="muted">${mates}</div>${pips(s)}</div>
      <div class="vs">VS</div>
      <div class="side r"><div class="name">${esc(opp.name)}</div><div class="muted">${(opp.players || []).map((p) => esc(p.name)).join(" · ")}</div>
      <div class="muted" style="font-size:13px">Bots at ${esc((opp.players || []).map((p) => p.rank).join(" / "))}</div></div>
    </div>
    <div class="actions">
      ${g.state === "playing" || g.state === "loading"
        ? `<button class="btn big" data-nav data-key="h-game" data-act="game">BACK TO GAME</button>`
        : `<button class="btn big" data-nav data-key="h-play" data-act="play" ${short ? "disabled" : ""}>${s.game_no > 1 ? "PLAY GAME " + s.game_no : "PLAY MATCH"}</button>
           <button class="btn ghost" data-nav data-key="h-sim" data-act="sim">SIM</button>`}
      <div class="note">${short ? "You need two teammates: check Offers." : s.games.length ? "Games: " + fmtGames(s.games) : esc(V.event.maps?.slice(0, 3).join(" · ") || "")}</div>
    </div></section>`;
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

function home() {
  const offers = V.offers || [];
  return `<div class="grid-home">
    <div class="col">${matchCard()}${pathPanel()}${statsRow()}</div>
    <aside class="col">
      <section class="panel" aria-label="Offers"><div class="head"><h2>OFFERS</h2><button class="link" data-nav data-key="h-all" data-act="goto" data-id="offers">See all</button></div>
        ${offers.length ? offers.slice(0, 3).map((o) => offerRow(o)).join("") : `<div class="empty">No offers yet. Results get you noticed.</div>`}</section>
      <section class="panel" style="flex:1" aria-label="News"><div class="head"><h2>NEWS</h2><span class="credit">Pro scene: Liquipedia</span></div>
        ${newsList((V.news || []).slice(0, 7))}</section>
    </aside></div>`;
}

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
    <section class="col" style="gap:12px" aria-label="Inbox"><h2>INBOX</h2>
      ${offers.length ? offers.map((x) => offerRow(x, o && x.id === o.id)).join("") : `<div class="empty">Empty for now.</div>`}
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

function team() {
  const t = V.team;
  const hist = (V.history || []).slice().reverse();
  return `<div class="col">
    <div class="head" style="display:flex;justify-content:space-between;align-items:baseline"><h2 style="font-size:40px">${esc(t.name || "No team")}</h2>
      <span class="muted">${esc(V.tier_name)}${t.rating ? ` · team rating ${t.rating}` : ""}</span></div>
    <div class="three">${(t.players || []).map((p) => `<div class="player ${p.you ? "you" : ""}"><div class="label">${p.you ? "YOU" : "TEAMMATE"}</div>
      <div class="n">${esc(p.name)}</div><div class="muted">${esc(p.rank)} · rating ${p.rating}</div></div>`).join("")}
      ${Array.from({ length: Math.max(0, 3 - (t.players || []).length) }, () => `<div class="player" style="border:1px dashed #3A4766"><div class="label">OPEN SPOT</div><div class="n faint">—</div><button class="link" style="text-align:left" data-nav data-act="goto" data-id="offers">Find a teammate</button></div>`).join("")}</div>
    <div class="two">
      <section class="panel"><h2>CAREER HISTORY</h2>${hist.length ? `<table><tr><th>Season</th><th>Event</th><th>Team</th><th class="num">Place</th></tr>
        ${hist.map((h) => `<tr><td>${h.season}</td><td>${esc(h.event)}</td><td>${esc(h.team)}</td><td class="num">${esc(h.place)}</td></tr>`).join("")}</table>` : `<div class="empty">Your story starts now.</div>`}</section>
      <section class="panel"><h2>TITLES</h2>${V.player.titles.length ? V.player.titles.map((x) => `<div class="row" style="background:var(--panel2)"><div class="ic pro">WIN</div><div class="t"><b>${esc(x)}</b></div></div>`).join("") : `<div class="empty">None yet.</div>`}
        <div style="margin-top:auto"><button class="btn small" data-nav data-key="t-retire" data-act="retire">NEW CAREER</button></div></section>
    </div></div>`;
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
  if (V?.exists && tab !== "home") { tab = "home"; return render(); }
  if (inGame()) { location.href = "/game.html"; return; }    // the in-game front menu
  backToGame();
}

function cycleTab(d) {
  if (!V?.exists) return;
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
document.addEventListener("focusin", (e) => { if (padMode) e.target.classList?.add("pad-focus"); });
document.addEventListener("focusout", (e) => e.target.classList?.remove("pad-focus"));

// gamepad: A select, B back, X -, Y sim, LB/RB tabs, Start play, d-pad / left stick move
const held = {};
let stickAt = 0;
// in the game the plugin reads the controller and sends its buttons here
window.rlphPad = (b) => {
  padMode = true;
  ({ a: press, b: back, y: () => V?.series && sim(), lb: () => cycleTab(-1), rb: () => cycleTab(1),
     start: () => V?.series && play(), up: () => move("up"), down: () => move("down"),
     left: () => stepSelect(-1) || move("left"), right: () => stepSelect(1) || move("right") })[b]?.();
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
    edge(9, () => V?.series && play());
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
