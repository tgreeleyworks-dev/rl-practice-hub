// Team badges, generated from the team name (no real logos): colours, outline and an emblem that fits the
// mascot (Bolts get a bolt, Foxes a beast, Hawks a wing...). Teams without a mascot get their initials.
"use strict";

const CREST_COLORS = [
  ["#1E5BFF", "#FFD23F"], ["#E2541B", "#F4E9D8"], ["#0E8F6E", "#F2F2F2"], ["#7B2CBF", "#FFC93C"],
  ["#C8102E", "#FFFFFF"], ["#0B3D91", "#48C6FF"], ["#23272F", "#FF6A1A"], ["#14746F", "#FFD23F"],
  ["#B5179E", "#F4E9D8"], ["#2D6A4F", "#B7E4C7"], ["#1D3557", "#E63946"], ["#F77F00", "#14213D"],
];
const CREST_SHAPES = {
  shield: "M23 2 L43 9 V26 C43 38 34 46 23 50 C12 46 3 38 3 26 V9 Z",
  round: "M23 3 A23 23 0 1 1 22.9 3 Z",
  hex: "M23 2 L43 13.5 V38.5 L23 50 L3 38.5 V13.5 Z",
};
const EMBLEMS = {
  bolt: "M26 10 L14 29 H22 L18 43 L32 22 H24 Z",
  wing: "M8 32 C13 18 25 13 38 13 C32 17 31 20 35 22 C27 22 23 26 25 30 C18 28 13 30 8 35 Z",
  beast: "M12 37 L16 14 L23 22 L30 14 L34 37 L23 31 Z",
  star: "M23 11 L26.6 21.6 L37.8 21.8 L28.9 28.6 L32.1 39.4 L23 33 L13.9 39.4 L17.1 28.6 L8.2 21.8 L19.4 21.6 Z",
  wave: "M7 33 C12 23 19 22 23 29 C27 36 33 35 39 26 V39 H7 Z M7 22 C12 15 18 15 22 20",
  helmet: "M12 36 V25 C12 17 17 12 23 12 C29 12 34 17 34 25 V36 H28 V27 H18 V36 Z",
  snake: "M31 14 C21 11 14 17 20 23 C26 28 30 31 24 37 C20 40 15 38 13 35 L17 33 C20 36 23 35 22 32 C20 29 10 26 14 19 C17 13 26 11 33 17 Z",
  ghost: "M14 39 V24 C14 16 18 12 23 12 C28 12 32 16 32 24 V39 L28 35 L23 39 L18 35 Z",
  rocket: "M23 9 C29 15 30 24 28 32 H18 C16 24 17 15 23 9 Z M18 32 L13 39 L18 37 Z M28 32 L33 39 L28 37 Z",
};
const MASCOT_EMBLEM = {
  bolts: "bolt", storm: "bolt", hawks: "wing", ravens: "wing", owls: "wing", jets: "rocket", rockets: "rocket",
  comets: "star", pioneers: "star", wolves: "beast", foxes: "beast", lynx: "beast", coyotes: "beast", mustangs: "beast",
  titans: "helmet", spartans: "helmet", vipers: "snake", hornets: "snake", sharks: "wave", phantoms: "ghost",
};

function crestHash(s) {
  let h = 2166136261;
  for (const ch of String(s)) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); }
  return h >>> 0;
}

function crest(name, size = 48, extra = "") {
  const n = String(name || "?");
  const h = crestHash(n);
  const [bg, fg] = CREST_COLORS[h % CREST_COLORS.length];
  const shape = Object.values(CREST_SHAPES)[(h >>> 8) % 3];
  const words = n.split(/\s+/).filter(Boolean);
  const emblem = EMBLEMS[MASCOT_EMBLEM[(words[words.length - 1] || "").toLowerCase()]];
  const initials = words.filter((w) => /^[A-Za-z0-9]/.test(w)).map((w) => w[0]).join("").slice(0, 3).toUpperCase() || "?";
  const inner = emblem
    ? `<path d="${emblem}" fill="${fg}" stroke="${fg}" stroke-width="${emblem.includes(" M7 22") ? 2.5 : 0}" stroke-linecap="round"/>`
    : `<text x="23" y="${initials.length > 2 ? 31 : 33}" text-anchor="middle" font-family="Saira Condensed, Bahnschrift, sans-serif" font-weight="800" font-size="${initials.length > 2 ? 15 : 19}" fill="${fg}">${initials}</text>`;
  return `<svg class="crest" ${extra} width="${size}" height="${Math.round(size * 52 / 46)}" viewBox="0 0 46 52" aria-hidden="true"><path d="${shape}" fill="${bg}" stroke="${fg}" stroke-width="2.5"/>${inner}</svg>`;
}
