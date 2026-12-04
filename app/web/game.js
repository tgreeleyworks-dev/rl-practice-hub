// Front menu inside Rocket League (drawn by the RL Practice Hub BakkesMod plugin).
// window.rlph(msg) is added by the plugin: "show", "hide", "freeplay".
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const toPlugin = (m) => { if (typeof window.rlph === "function") window.rlph(m); };

async function load() {
  let v;
  try { v = await fetch("/api/career", { cache: "no-store" }).then((r) => r.json()); } catch { return; }
  if (!v.exists) return;
  const t = v.team || {};
  $("#careerTitle").textContent = (t.name || "YOUR CAREER").toUpperCase();
  $("#careerText").textContent = [v.tier_name, v.event?.name].filter(Boolean).join(" · ");
  const s = v.series;
  $("#careerNext").innerHTML = s ? `<span class="pill">NEXT</span>vs ${esc(s.opponent?.name || "")} · Game ${s.game_no} · ${s.wins}-${s.losses}` : "";
  $("#who").innerHTML = `<div class="label">${esc(v.player?.rank_name || v.tier_name || "")}</div>${esc(v.player?.name || "")}`;
}

function go(what) {
  if (what === "career") location.href = "/career.html";
  else if (what === "friends") location.href = "/";
  else if (what === "freeplay") toPlugin("freeplay");
  else if (what === "rl") toPlugin("hide");
}
$$("[data-go]").forEach((b) => (b.onclick = () => go(b.dataset.go)));

// controller / keyboard: the plugin sends pad buttons through window.rlphPad
function move(dir) {
  const els = $$("[data-nav]");
  const cur = document.activeElement;
  if (!els.includes(cur)) return $("#tCareer").focus();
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
  best?.focus();
}
const press = () => document.activeElement?.matches("[data-nav]") && document.activeElement.click();
window.rlphPad = (b) => {
  if (["up", "down", "left", "right"].includes(b)) move(b);
  else if (b === "a") press();
  else if (b === "b") go("rl");
};
window.rlphShown = () => { load(); if (!document.activeElement?.matches("[data-nav]")) $("#tCareer").focus(); };
document.addEventListener("keydown", (e) => {
  const dirs = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
  if (dirs[e.key]) { e.preventDefault(); move(dirs[e.key]); }
  else if (e.key === "Escape") { e.preventDefault(); go("rl"); }
});

$("#tCareer").focus();
load();
setInterval(load, 5000);
