// Front menu inside Rocket League (drawn by the RL Practice Hub BakkesMod plugin).
// window.rlph(msg) is added by the plugin: "show", "hide", "freeplay".
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const toPlugin = (m) => { if (typeof window.rlph === "function") window.rlph(m); };

const HEADLINES = { hs: "VARSITY TO<br>THE RLCS", college: "CAMPUS TO<br>THE RLCS", bubble: "ONE SPLIT<br>FROM PRO", pro: "CHASE<br>THE WORLDS" };

async function load() {
  let v;
  try { v = await fetch("/api/career", { cache: "no-store" }).then((r) => r.json()); } catch { return; }
  if (!v.exists) return;
  const t = v.team || {}, p = v.player || {}, s = v.series;
  const [c1, c2] = CREST_COLORS[crestHash(t.name || "") % CREST_COLORS.length];
  const lum = (h) => [1, 3, 5].reduce((n, i, k) => n + parseInt(h.slice(i, i + 2), 16) * [0.3, 0.59, 0.11][k], 0);
  document.documentElement.style.setProperty("--team", lum(c1) < 60 ? c2 : c1);   // a near-black crest would hide the car
  document.documentElement.style.setProperty("--team2", c2);
  const year = v.school ? `YEAR ${v.school.year}` : v.season?.label?.toUpperCase();
  $("#kicker").textContent = ["YOUR CAREER", (v.tier_name || "").toUpperCase(), year].filter(Boolean).join(" · ");
  $("#headline").innerHTML = HEADLINES[v.tier] || HEADLINES.pro;
  const unread = (v.inbox || []).find((m) => !m.read);
  const when = v.round ? `Week ${v.round.n} of ${v.event?.name || "the split"}.` : v.event?.name ? `${v.event.name}.` : "";
  $("#lede").textContent = unread ? `${unread.from}: ${unread.text}` : when || "Between events. Open your career to see what's next.";
  $("#crest").innerHTML = crest(t.name || p.name, 120);
  $("#careerTitle").textContent = "CONTINUE";
  $("#careerNext").innerHTML = s
    ? `<span class="pill">NEXT</span><span class="t">vs ${esc(s.opponent?.name || "")} · ${s.game_no > 1 ? `Game ${s.game_no} · ${s.wins}-${s.losses}` : `Best of ${s.bo}`}</span>`
    : v.offers?.length ? `<span class="pill">OFFERS</span><span class="t">${v.offers.length} waiting</span>` : `<span class="pill">GO</span><span class="t">${esc(t.name || "Your career")}</span>`;
  const ini = (p.name || "?").slice(0, 2).toUpperCase();
  $("#who").innerHTML = `<div><b>${esc(p.name || "")}</b><span>${esc([p.rank, t.name].filter(Boolean).join(" · "))}</span></div><div class="av">${esc(ini)}</div>`;
}

function go(what) {
  if (what === "career") location.href = "/career.html";
  else if (what === "friends") location.href = "/";
  else if (what === "freeplay") toPlugin("freeplay");
  else if (what === "rl") toPlugin("hide");
}
$$("[data-go]").forEach((b) => (b.onclick = () => go(b.dataset.go)));

// controller / keyboard: the plugin sends pad buttons through window.rlphPad
// the highlight is a class, not :focus: the page in the game is never the focused window
function pick(el) {
  $$("[data-nav]").forEach((b) => b.classList.toggle("sel", b === el));
  el.focus();
}
function move(dir) {
  const els = $$("[data-nav]");
  const cur = document.activeElement;
  if (!els.includes(cur)) return pick($("#tCareer"));
  const a = cur.getBoundingClientRect();
  let best = null, bestD = Infinity;
  for (const e of els) {
    if (e === cur) continue;
    const b = e.getBoundingClientRect();
    const dx = (b.left + b.width / 2) - (a.left + a.width / 2), dy = (b.top + b.height / 2) - (a.top + a.height / 2);
    const along = { left: -dx, right: dx, up: -dy, down: dy }[dir];
    if (along <= 4) continue;
    const d = along + (dir === "left" || dir === "right" ? Math.abs(dy) : Math.abs(dx)) * 2;
    if (d < bestD) { bestD = d; best = e; }
  }
  if (best) pick(best);
}
const press = () => document.activeElement?.matches("[data-nav]") && document.activeElement.click();
window.rlphPad = (b) => {
  if (["up", "down", "left", "right"].includes(b)) move(b);
  else if (b === "a") press();
  else if (b === "b") go("rl");
};
window.rlphShown = () => { load(); if (!document.activeElement?.matches("[data-nav]")) pick($("#tCareer")); };
document.addEventListener("keydown", (e) => {
  const dirs = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
  if (dirs[e.key]) { e.preventDefault(); move(dirs[e.key]); }
  else if (e.key === "Escape") { e.preventDefault(); go("rl"); }
});

$$("[data-nav]").forEach((b) => b.addEventListener("mouseenter", () => pick(b)));
pick($("#tCareer"));
load();
setInterval(load, 5000);
