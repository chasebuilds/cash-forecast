"""Single-file Glass UI report. Built from the JSON dict, so a saved snapshot can be re-rendered.

No network requests: system fonts, inline CSS, inline SVG charts, inline script.
"""

from __future__ import annotations

import json
from decimal import Decimal
from html import escape

from .ap import Terms, annualized_rate
from .engine import DISB_ORDER, RECEIPT_ORDER, SCENARIOS, label, ordered
from .money import fmt

CSS = r"""
:root {
  --wall: #cdb9a3; --wall-2: #e9ddcf; --wood: #6b4a33; --wood-2: #8a6447; --floor: #b89a80; --glow: #fff6e6; --leaf: #6f7f52; --sofa-1: #4a3a30; --sofa-2: #2c221c; --paper: #fbf6ee;
  --ink: #2a2019; --ink-2: rgba(42, 32, 25, .66); --ink-3: rgba(42, 32, 25, .40);
  --glass: rgba(255, 250, 244, .20); --glass-edge: rgba(255, 255, 255, .55); --card: rgba(255, 252, 248, .52); --card-hi: rgba(255, 255, 255, .78); --solidcard: rgba(255, 252, 248, .86);
  --shadow: rgba(70, 40, 20, .22);
  --me: #e2583a; --good: #1f8a66; --good-bg: rgba(31, 154, 114, .14); --bad: #c8452c; --bad-bg: rgba(226, 88, 58, .14); --warn: #9a5f0d; --warn-bg: rgba(200, 130, 20, .15);
  --band: rgba(226, 88, 58, .16); --line: #2a2019; --minl: #c8452c;
  --solid: #2a2019; --solid-fg: #fbf5ee; --orb-hi: #fff; --orb-lo: #3f6532;
  --f-ui: "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
  --f-num: ui-monospace, "Cascadia Mono", "SF Mono", Consolas, "Liberation Mono", monospace;
  --r-lg: 28px; --r-md: 18px; --r-pill: 999px;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24; --paper: #3a2d24;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .90);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --band: rgba(255, 122, 85, .22); --line: #f6ece2; --minl: #ff8a6a;
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark } }
:root[data-theme="dark"] {
  --wall: #2a1f19; --wall-2: #3b2c22; --wood: #1d140e; --wood-2: #33241a; --floor: #241a14; --glow: #ffb867; --leaf: #2f3a24; --paper: #3a2d24;
  --ink: #f6ece2; --ink-2: rgba(246, 236, 226, .70); --ink-3: rgba(246, 236, 226, .42);
  --glass: rgba(34, 24, 18, .32); --glass-edge: rgba(255, 255, 255, .14); --card: rgba(48, 36, 28, .55); --card-hi: rgba(70, 54, 42, .75); --solidcard: rgba(40, 30, 23, .90);
  --shadow: rgba(0, 0, 0, .45); --me: #ff7a55; --good: #4fd1a1; --good-bg: rgba(79, 209, 161, .14); --bad: #ff8a6a; --bad-bg: rgba(255, 122, 85, .16); --warn: #f0b45a; --warn-bg: rgba(240, 180, 90, .15);
  --band: rgba(255, 122, 85, .22); --line: #f6ece2; --minl: #ff8a6a;
  --solid: #f6ece2; --solid-fg: #2a2019; color-scheme: dark }

* { box-sizing: border-box }
html, body { min-height: 100%; margin: 0 }
body { background: var(--wall); color: var(--ink); font-family: var(--f-ui); font-size: 14px; line-height: 1.5; -webkit-font-smoothing: antialiased }
.num { font-family: var(--f-num); font-variant-numeric: tabular-nums; letter-spacing: -.02em }

.room { position: fixed; inset: 0; z-index: 0; overflow: hidden;
  background: radial-gradient(60% 50% at 78% 18%, var(--glow), transparent 70%), linear-gradient(180deg, var(--wall-2) 0%, var(--wall) 62%, var(--floor) 62.2%, var(--floor) 100%) }
.room i { position: absolute; display: block }
.room .panel { left: 0; top: 0; width: 13%; height: 70%; background: repeating-linear-gradient(90deg, var(--wood) 0 18px, var(--wood-2) 18px 22px) }
.room .shelf { right: 6%; top: 8%; width: 30%; height: 46%; border-radius: 6px; background: linear-gradient(180deg, var(--wood-2), var(--wood)); box-shadow: inset 0 -14px 0 rgba(0,0,0,.18) }
.room .window { right: 9%; top: 11%; width: 24%; height: 34%; border-radius: 4px; background: linear-gradient(160deg, var(--glow), var(--wall-2)); opacity: .9 }
.room .sofa { left: -4%; bottom: 8%; width: 34%; height: 22%; border-radius: 40px 40px 12px 12px; background: linear-gradient(180deg, var(--sofa-1), var(--sofa-2)) }
.room .lamp { left: 26%; top: 18%; width: 160px; height: 160px; border-radius: 50%; background: radial-gradient(circle, var(--glow) 0%, transparent 65%) }
.room .plant { right: 2%; bottom: 14%; width: 120px; height: 240px; border-radius: 60px 60px 20px 20px; background: radial-gradient(ellipse at 50% 30%, var(--leaf), transparent 70%) }
.room .table { left: 40%; bottom: 4%; width: 26%; height: 9%; border-radius: 50%; background: radial-gradient(ellipse, var(--wood-2), var(--wood) 70%, transparent 72%) }
/* Subject object: a 13-square wall planner, one square per forecast week */
.room .planner { left: 16%; top: 9%; width: 17%; height: 22%; border-radius: 6px; background: var(--paper); box-shadow: 0 10px 24px -10px var(--shadow) }
.room .planner::before { content: ""; position: absolute; inset: 22% 8% 8%; background:
  repeating-linear-gradient(90deg, transparent 0 calc(25% - 2px), var(--wood-2) calc(25% - 2px) 25%),
  repeating-linear-gradient(180deg, transparent 0 calc(25% - 2px), var(--wood-2) calc(25% - 2px) 25%); opacity: .35 }
.room .planner::after { content: ""; position: absolute; left: 8%; right: 8%; top: 7%; height: 9%; border-radius: 3px; background: var(--me); opacity: .8 }

.glass { background: var(--glass); -webkit-backdrop-filter: blur(26px) saturate(150%); backdrop-filter: blur(26px) saturate(150%);
  border: 1px solid var(--glass-edge); box-shadow: inset 0 1px 0 var(--glass-edge), 0 24px 60px -20px var(--shadow) }
.card { background: var(--card); border: 1px solid var(--glass-edge); border-radius: var(--r-md); box-shadow: inset 0 1px 0 var(--glass-edge);
  transition: transform .25s cubic-bezier(.2,.8,.2,1), background .25s }
.card.lift:hover { transform: translateY(-4px); background: var(--card-hi) }
.card.solid-read { background: var(--solidcard) }

.app { position: relative; z-index: 1; max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px;
  padding-block: 18px 110px; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)) }

.bar { display: flex; align-items: center; gap: 12px; padding: 7px 8px; border-radius: var(--r-pill) }
.who { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 13px; white-space: nowrap }
.who b { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--solid); color: var(--solid-fg); font-size: 11px; letter-spacing: .04em }
.mid { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; max-width: 440px; margin: 0 auto; padding: 7px 14px; border-radius: var(--r-pill); background: var(--card); font-size: 13px; color: var(--ink-2); overflow: hidden; white-space: nowrap; text-overflow: ellipsis }
.mid .orb { flex: none; width: 14px; height: 14px; border-radius: 50%; background: radial-gradient(circle at 35% 35%, var(--orb-hi), var(--me) 55%, var(--orb-lo)) }
.chip { font-size: 12px; padding: 6px 12px; border-radius: var(--r-pill); background: var(--card); white-space: nowrap; color: var(--ink-2) }
.themebtn { flex: none; width: 34px; height: 34px; border-radius: 50%; border: 0; background: var(--card); color: var(--ink); display: grid; place-items: center; cursor: pointer }
.themebtn svg { width: 16px; height: 16px }

.stage { border-radius: var(--r-lg); padding: clamp(18px, 3vw, 30px); min-height: 60vh }
.head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 6px }
h1 { margin: 0; font-size: clamp(24px, 3.4vw, 32px); font-weight: 600; letter-spacing: -.025em; text-wrap: balance }
.sub { margin: 4px 0 0; color: var(--ink-2); max-width: 70ch }
.tag { font-family: var(--f-num); font-size: 11px; padding: 7px 12px; border-radius: var(--r-pill); background: var(--solid); color: var(--solid-fg); white-space: nowrap }

.view { display: flex; flex-direction: column; gap: 14px }
.view[hidden] { display: none }
.view.enter { animation: unfrost .45s cubic-bezier(.2,.8,.2,1) both }
@keyframes unfrost { from { filter: blur(14px); opacity: .25; transform: scale(.985) } to { filter: none; opacity: 1; transform: none } }

.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px }
.tile { padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; min-width: 0 }
.tile .lbl { font-size: 12px; color: var(--ink-2); display: flex; align-items: center; gap: 6px }
.tile .big { font-size: 26px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
.tile.solid { background: var(--solid); color: var(--solid-fg); border-color: transparent }
.tile.solid .lbl, .tile.solid .note { color: inherit; opacity: .78 }
.note { font-size: 12px; color: var(--ink-2) }
.pill { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--r-pill); width: fit-content; white-space: nowrap }
.pill.good { background: var(--good-bg); color: var(--good) }
.pill.bad { background: var(--bad-bg); color: var(--bad) }
.pill.warn { background: var(--warn-bg); color: var(--warn) }
.pill.flat { background: var(--card); color: var(--ink-2) }

.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 14px }
.panel-card { padding: 18px 20px; min-width: 0 }
.panel-card h2 { margin: 0 0 8px; font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 6px; flex-wrap: wrap }
.panel-card p { margin: 0 0 10px; max-width: 72ch }
.panel-card p:last-child { margin-bottom: 0 }
.row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 10px }
.row-head h2 { margin: 0 }
.legend { display: flex; gap: 14px; font-size: 12px; color: var(--ink-2); flex-wrap: wrap }
.legend span { display: inline-flex; align-items: center; gap: 6px }
.legend .sw { width: 14px; height: 8px; border-radius: 3px; background: var(--c) }
.legend .ln { width: 16px; height: 0; border-top: 2px solid var(--c) }
.legend .dash { width: 16px; height: 0; border-top: 2px dashed var(--c) }

svg.chart { width: 100%; height: auto; display: block; overflow: visible }
svg.chart text { fill: var(--ink-2); font-family: var(--f-num); font-size: 11px }
svg.chart .gridl { stroke: var(--ink-3); stroke-opacity: .35; stroke-width: 1 }
svg.chart .band { fill: var(--band) }
svg.chart .baseline { fill: none; stroke: var(--line); stroke-width: 2.5; stroke-linejoin: round }
svg.chart .minline { stroke: var(--minl); stroke-width: 1.5; stroke-dasharray: 6 5 }
svg.chart .minlbl { fill: var(--minl) }
svg.chart .pt { fill: var(--line); stroke: var(--card-hi); stroke-width: 2 }
svg.chart .pt.draw { fill: var(--warn) }
svg.chart .pt.breach { fill: var(--bad) }
svg.chart .hit { fill: transparent; cursor: help }
svg.chart .hit:hover, svg.chart .hit:focus-visible { fill: var(--card); outline: none }
svg.chart .bar { fill: var(--warn); opacity: .8 }
svg.chart .bar.a { fill: var(--me) }
svg.chart .bar.f { fill: var(--ink-3) }

table { width: 100%; border-collapse: collapse; font-size: 13px }
th { text-align: left; font-weight: 500; color: var(--ink-2); font-size: 12px; padding: 0 10px 10px; white-space: nowrap }
td { padding: 8px 10px; border-top: 1px solid var(--glass-edge); vertical-align: top }
tbody tr:hover td { background: var(--card) }
td.n, th.n { text-align: right; white-space: nowrap }
tr.total td { font-weight: 600 }
tr.sec td { color: var(--ink-2); font-size: 11.5px; text-transform: uppercase; letter-spacing: .06em; padding-top: 14px }
tr.key td { font-weight: 600; background: var(--card) }
td.neg { color: var(--bad) }
td.flag { background: var(--bad-bg) }
td.drawc { background: var(--warn-bg) }
.scroll { overflow-x: auto }
.scroll table { min-width: 400px }
.scroll table.fit { min-width: 0 }
.scroll table.wide { min-width: 980px; font-size: 12px }
table.wide td, table.wide th { padding: 7px 5px }
table.wide th:first-child, table.wide td:first-child { position: sticky; left: 0; background: var(--solidcard); z-index: 1; min-width: 150px; padding-left: 8px }

.seg { display: inline-flex; gap: 4px; padding: 4px; border-radius: var(--r-pill); background: var(--card) }
.seg button { font: inherit; font-size: 12.5px; border: 0; background: transparent; color: var(--ink-2); padding: 6px 12px; border-radius: var(--r-pill); cursor: pointer }
.seg button[aria-pressed="true"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }

.steps { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 8px; max-width: 74ch }
pre { margin: 0; font: 12px/1.55 var(--f-num); overflow-x: auto; white-space: pre }
.hint { font-size: 11.5px; color: var(--ink-3); margin-top: 10px }
dl.kv { display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; margin: 0; font-size: 13px }
dl.kv dt { color: var(--ink-2) }
dl.kv dd { margin: 0 }

[data-tip] { cursor: help }
.i { flex: none; display: inline-grid; place-items: center; width: 15px; height: 15px; border-radius: 50%; font-size: 10px; font-weight: 700; line-height: 1;
  border: 1px solid currentColor; opacity: .7; font-family: var(--f-ui) }
.i:hover, .i:focus-visible { opacity: 1 }
.tip { position: fixed; z-index: 30; left: 0; top: 0; max-width: min(300px, calc(100vw - 24px)); padding: 11px 13px; border-radius: 14px;
  background: var(--solid); color: var(--solid-fg); font-size: 12.5px; line-height: 1.5; box-shadow: 0 14px 34px -10px var(--shadow);
  pointer-events: none; opacity: 0; transform: translateY(4px); transition: opacity .15s, transform .15s }
.tip.on { opacity: 1; transform: none }
.tip .t { display: block; font-weight: 600; margin-bottom: 3px }
.tip .r { display: flex; justify-content: space-between; gap: 14px }
.tip .v { font-family: var(--f-num); font-variant-numeric: tabular-nums }
.tip hr { border: 0; border-top: 1px solid currentColor; opacity: .2; margin: 7px 0 }

.dock { position: fixed; z-index: 5; left: 50%; transform: translateX(-50%); bottom: calc(16px + env(safe-area-inset-bottom, 0px));
  display: flex; gap: 4px; padding: 6px; border-radius: var(--r-pill); max-width: calc(100vw - 24px); overflow-x: auto }
.dock button { font: inherit; font-size: 13px; font-weight: 500; color: var(--ink-2); background: transparent; border: 0; padding: 9px 15px; border-radius: var(--r-pill); cursor: pointer; transition: background .2s, color .2s; white-space: nowrap }
.dock button:hover { color: var(--ink) }
.dock button[aria-current="page"] { background: var(--card-hi); color: var(--ink); box-shadow: 0 4px 14px -6px var(--shadow) }
button:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--me); outline-offset: 2px }

@media (prefers-reduced-motion: reduce) { .view.enter { animation: none } .card, .tip, .dock button { transition: none } .card.lift:hover { transform: none } }
@media (max-width: 860px) { .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)) } .bar .chip { display: none } }
@media (max-width: 520px) { .who span { display: none } .tile .big { font-size: 21px } .dock button { padding: 9px 11px; font-size: 12.5px } }
"""

SCRIPT = r"""
const DATA = JSON.parse(document.getElementById("cf-data").textContent);
const TIPS = DATA.tips;
const tip = document.getElementById("tip");
const fmt = s => Math.round(Number(s)).toLocaleString("en-US");
function weekTip(i) {
  const b = DATA.band[i], w = DATA.base[i];
  return `<span class="t">Week ${b.week}, starting ${b.start}</span>
    <div class="r"><span>Base closing cash</span><span class="v">${fmt(b.base)}</span></div>
    <div class="r"><span>Downside</span><span class="v">${fmt(b.downside)}</span></div>
    <div class="r"><span>Upside</span><span class="v">${fmt(b.upside)}</span></div><hr>
    <div class="r"><span>Receipts</span><span class="v">${fmt(w.total_receipts)}</span></div>
    <div class="r"><span>Disbursements</span><span class="v">${fmt(w.total_disbursements)}</span></div>
    <div class="r"><span>Revolver draw</span><span class="v">${fmt(w.draw)}</span></div>
    <div class="r"><span>Repayment</span><span class="v">${fmt(w.repay)}</span></div>
    <div class="r"><span>Revolver balance</span><span class="v">${fmt(w.revolver_close)}</span></div>`;
}
let tipFor = null;
function tipHTML(el) {
  if (el.dataset.w) return weekTip(+el.dataset.w);
  return TIPS[el.dataset.tip] || "";
}
function showTip(el) {
  const html = tipHTML(el);
  if (!html) return hideTip();
  tipFor = el; tip.innerHTML = html; tip.classList.add("on");
  const r = el.getBoundingClientRect(), t = tip.getBoundingClientRect(), pad = 12;
  const left = Math.max(pad, Math.min(r.left + r.width / 2 - t.width / 2, innerWidth - t.width - pad));
  let top = r.top - t.height - 10;
  if (top < pad) top = Math.min(r.bottom + 10, innerHeight - t.height - pad);
  tip.style.left = left + "px"; tip.style.top = Math.max(pad, top) + "px";
}
function hideTip() { tipFor = null; tip.classList.remove("on") }
const SEL = "[data-tip],[data-w]";
document.addEventListener("pointerover", e => {
  if (e.pointerType !== "mouse") return;
  const el = e.target.closest(SEL);
  if (el && el !== tipFor) showTip(el); else if (!el && tipFor) hideTip();
});
document.addEventListener("click", e => {
  const el = e.target.closest(SEL);
  if (el) { el === tipFor && e.pointerType !== "mouse" ? hideTip() : showTip(el) } else hideTip();
});
document.addEventListener("focusin", e => { const el = e.target.closest(SEL); if (el && e.target === el) showTip(el) });
document.addEventListener("focusout", hideTip);
document.addEventListener("keydown", e => { if (e.key === "Escape") hideTip() });
addEventListener("scroll", hideTip, {passive: true});
addEventListener("resize", hideTip);

/* Theme: ?theme=dark|light in the URL wins, then the saved choice, then the system setting */
const root = document.documentElement;
function setTheme(t, save) {
  if (t === "dark" || t === "light") root.dataset.theme = t; else delete root.dataset.theme;
  if (save) { try { localStorage.setItem("cf-theme", t) } catch (_) {} }
}
const qTheme = new URLSearchParams(location.search).get("theme");
let saved = null; try { saved = localStorage.getItem("cf-theme") } catch (_) {}
setTheme(qTheme || saved, false);
document.getElementById("theme").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  setTheme(dark ? "light" : "dark", true);
});

/* Grid scenario switch */
document.querySelectorAll("[data-scn]").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll("[data-scn]").forEach(x => x.setAttribute("aria-pressed", x === b ? "true" : "false"));
  document.querySelectorAll("[data-grid]").forEach(g => g.hidden = g.dataset.grid !== b.dataset.scn);
}));

const views = [...document.querySelectorAll(".view")].map(v => v.dataset.view);
function show(name, keepHash) {
  hideTip();
  const cur = views.includes(name) ? name : views[0];
  document.querySelectorAll(".view").forEach(v => {
    const on = v.dataset.view === cur;
    v.hidden = !on; v.classList.toggle("enter", on);
  });
  document.querySelectorAll(".dock button").forEach(b => b.dataset.view === cur ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  if (!keepHash) { try { history.replaceState(null, "", location.search + "#" + cur) } catch (_) {} scrollTo({top: 0}) }
}
document.querySelectorAll(".dock button").forEach(b => b.addEventListener("click", () => show(b.dataset.view)));
addEventListener("hashchange", () => show(location.hash.slice(1), true));
show(location.hash.slice(1), true);
"""

SUN = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">'
       '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>')

TIPS = {
    "band": "<span class=\"t\">Scenario band</span>The shaded area runs from the lowest to the highest closing cash across the downside, base and upside scenarios. The dark line is the base case.",
    "min": "<span class=\"t\">Minimum cash</span>The cash floor from the config. The revolver draws to keep closing cash at or above it.",
    "lowest": "<span class=\"t\">Lowest base cash</span>The smallest closing cash in the base case, after any revolver draw.",
    "revolver": "<span class=\"t\">Revolver</span>A line of credit. When a week would close below minimum cash, the model draws (in the configured increment). When cash is above minimum plus the cushion, it repays. Interest is charged weekly on the balance at the start of the week.",
    "disc": "<span class=\"t\">Early-pay discounts</span>A bill on 2/10 net 30 terms can be paid 2% lighter within 10 days. The model takes it only if every later week stays above minimum cash plus the buffer without borrowing.",
    "recon": "<span class=\"t\">Reconciliation</span>For every week and scenario: opening + receipts - disbursements + draws - repayments = closing, checked exactly in decimal arithmetic.",
    "median": "<span class=\"t\">Days late</span>Paid date minus due date on past invoices. Negative means early. p25 and p75 are the quarter points of the same history.",
    "profile": "<span class=\"t\">Profile</span>customer = this customer's own history (enough paid invoices). portfolio = pooled history of all customers, used when a customer has too little.",
    "mape": "<span class=\"t\">MAPE</span>Mean absolute percentage error: the average of |actual - forecast| / |actual| over elapsed weeks. Weeks with zero actual are skipped, since the ratio is undefined.",
    "wape": "<span class=\"t\">WAPE</span>Sum of |actual - forecast| divided by the sum of |actual|. Steadier than MAPE when some weeks are small.",
    "synthetic": "<span class=\"t\">Data</span>Inputs from the data folder. The bundled demo is synthetic: a fictional company with made-up customers and vendors.",
}


def _f(s: str | Decimal) -> str:
    return fmt(Decimal(s))


def _days(s: str) -> str:
    """Days-late figure without trailing zeros: 1.50 -> 1.5, 8.0 -> 8, -0.50 -> -0.5."""
    d = Decimal(s).quantize(Decimal("0.01"))
    text = f"{d:f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _info(key: str) -> str:
    return f'<span class="i" data-tip="{key}" tabindex="0" aria-label="What does this mean?">?</span>'


def _nice_step(span: Decimal) -> Decimal:
    raw = float(span) / 5 if span else 1.0
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return Decimal(str(m * mag))
    return Decimal(str(10 * mag))


def cash_chart(data: dict) -> str:
    band = data["band"]
    base = data["scenarios"]["base"]["weeks"]
    minc = Decimal(data["min_cash"])
    lows = [Decimal(b["low"]) for b in band]
    highs = [Decimal(b["high"]) for b in band]
    lo = min(lows + [minc, Decimal(0)])
    hi = max(highs + [minc])
    step = _nice_step(hi - lo)
    lo = (lo / step).to_integral_value(rounding="ROUND_FLOOR") * step
    hi = (hi / step).to_integral_value(rounding="ROUND_CEILING") * step
    if hi == lo:
        hi = lo + step
    W, H, L, R, T, B = 1000, 340, 74, 18, 16, 40
    n = len(band)
    xs = [L + (W - L - R) * (i + 0.5) / n for i in range(n)]

    def y(v: Decimal) -> float:
        return T + (H - T - B) * float((hi - v) / (hi - lo))

    parts = [f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Closing cash by week with scenario band and minimum cash line">']
    t = lo
    while t <= hi:
        yy = y(t)
        parts.append(f'<line class="gridl" x1="{L}" x2="{W - R}" y1="{yy:.1f}" y2="{yy:.1f}"/>'
                     f'<text x="{L - 8}" y="{yy + 4:.1f}" text-anchor="end">{fmt(t / 1000)}k</text>')
        t += step
    poly = [f"{x:.1f},{y(v):.1f}" for x, v in zip(xs, highs, strict=True)]
    poly += [f"{x:.1f},{y(v):.1f}" for x, v in reversed(list(zip(xs, lows, strict=True)))]
    parts.append(f'<polygon class="band" points="{" ".join(poly)}"/>')
    ym = y(minc)
    parts.append(f'<line class="minline" x1="{L}" x2="{W - R}" y1="{ym:.1f}" y2="{ym:.1f}"/>'
                 f'<text class="minlbl" x="{W - R}" y="{ym - 6:.1f}" text-anchor="end">minimum cash {_f(minc)}</text>')
    pts = " ".join(f"{x:.1f},{y(Decimal(w['closing'])):.1f}" for x, w in zip(xs, base, strict=True))
    parts.append(f'<polyline class="baseline" points="{pts}"/>')
    colw = (W - L - R) / n
    for i, (x, w) in enumerate(zip(xs, base, strict=True)):
        cls = "pt breach" if w["breach"] else "pt draw" if Decimal(w["draw"]) > 0 else "pt"
        parts.append(f'<circle class="{cls}" cx="{x:.1f}" cy="{y(Decimal(w["closing"])):.1f}" r="5"/>')
        parts.append(f'<text x="{x:.1f}" y="{H - 14}" text-anchor="middle">{band[i]["start"][5:]}</text>')
        parts.append(f'<rect class="hit" x="{x - colw / 2:.1f}" y="{T}" width="{colw:.1f}" height="{H - T - B}" '
                     f'data-w="{i}" tabindex="0" aria-label="Week {i + 1} details"/>')
    parts.append("</svg>")
    return "".join(parts)


def revolver_chart(data: dict) -> str:
    """Revolver balance by week: base (amber) next to downside (coral), scaled to the larger peak."""
    sc = data["scenarios"]
    base = [Decimal(w["revolver_close"]) for w in sc["base"]["weeks"]]
    down = [Decimal(w["revolver_close"]) for w in sc["downside"]["weeks"]]
    top = max(base + down + [Decimal(1)])
    W, H, L, R, T, B = 520, 210, 46, 8, 14, 30
    n = len(base)
    colw = (W - L - R) / n
    ih = H - T - B
    parts = [f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Revolver balance by week, base and downside">']
    for frac in (0, 0.5, 1):
        yy = T + ih * (1 - frac)
        parts.append(f'<line class="gridl" x1="{L}" x2="{W - R}" y1="{yy:.1f}" y2="{yy:.1f}"/>'
                     f'<text x="{L - 6}" y="{yy + 4:.1f}" text-anchor="end">{fmt(top * Decimal(str(frac)) / 1000)}k</text>')
    for i in range(n):
        x0 = L + colw * i
        for j, (v, cls) in enumerate(((base[i], "bar"), (down[i], "bar a"))):
            h = ih * float(v / top)
            parts.append(f'<rect class="{cls}" x="{x0 + colw * (0.14 + 0.37 * j):.1f}" y="{T + ih - h:.1f}" '
                         f'width="{colw * 0.34:.1f}" height="{h:.1f}" rx="2"/>')
        if i % 2 == 0:
            parts.append(f'<text x="{x0 + colw / 2:.1f}" y="{H - 10}" text-anchor="middle">{data["band"][i]["start"][5:]}</text>')
        parts.append(f'<rect class="hit" x="{x0:.1f}" y="{T}" width="{colw:.1f}" height="{ih}" data-w="{i}" tabindex="-1"/>')
    parts.append("</svg>")
    return "".join(parts)


def _tile(lbl: str, big: str, note: str = "", cls: str = "", tipkey: str = "") -> str:
    info = _info(tipkey) if tipkey else ""
    return (f'<div class="card lift tile {cls}"><span class="lbl">{escape(lbl)} {info}</span>'
            f'<span class="big num">{big}</span>{note}</div>')


def _overview(data: dict) -> str:
    sc = data["scenarios"]
    b, d, u = sc["base"]["summary"], sc["downside"]["summary"], sc["upside"]["summary"]
    pay = data["payables"]["summary"]
    weeks = data["weeks"]
    low_w = weeks[b["lowest_week"] - 1]["start"]
    breach_any = any(sc[n]["summary"]["breach_weeks"] for n in SCENARIOS)
    draw_pill = (f'<span class="pill warn">draws in week {", ".join(map(str, b["draw_weeks"]))}</span>'
                 if b["draw_weeks"] else '<span class="pill good">no draws in base</span>')
    taken = sum(1 for x in data["payables"]["bills"] if x["action"] == "take_discount")
    tiles = "".join([
        _tile("Opening cash", _f(data["opening_cash"]), f'<span class="pill flat">{len(data["accounts"])} accounts, {sum(1 for a in data["accounts"] if a["include"])} counted</span>'),
        _tile("Lowest base cash", _f(b["lowest_cash"]), f'<span class="note">week {b["lowest_week"]}, from {low_w}</span>', "solid", "lowest"),
        _tile("Peak revolver (base)", _f(b["peak_revolver"]), draw_pill, "", "revolver"),
        _tile("Discounts taken", _f(pay["discounts_taken"]), f'<span class="pill {"good" if taken else "flat"}">{taken} bills, missed {_f(pay["discounts_missed"])}</span>', "", "disc"),
    ])
    watch = []
    for n in SCENARIOS:
        s = sc[n]["summary"]
        if s["breach_weeks"]:
            watch.append(f'<li><b>{n}</b>: below minimum even after a full draw in week(s) {", ".join(map(str, s["breach_weeks"]))}.</li>')
        elif s["draw_weeks"]:
            watch.append(f'<li><b>{n}</b>: revolver draws in week(s) {", ".join(map(str, s["draw_weeks"]))}; peak balance {_f(s["peak_revolver"])}.</li>')
        else:
            watch.append(f"<li><b>{n}</b>: stays above minimum cash without borrowing.</li>")
    recon = data.get("reconciled", True)
    rows = "".join(
        f'<tr><td>{n}</td><td class="n num">{_f(sc[n]["summary"]["ending_cash"])}</td>'
        f'<td class="n num">{_f(sc[n]["summary"]["ending_revolver"])}</td><td class="n num">{_f(sc[n]["summary"]["ending_net_cash"])}</td>'
        f'<td class="n num">{_f(sc[n]["summary"]["lowest_cash"])}</td><td class="n num">{_f(sc[n]["summary"]["revolver_interest"])}</td></tr>'
        for n in SCENARIOS)
    return f"""
<div class="head"><div><h1>Will cash stay above {_f(data["min_cash"])} for the next {len(weeks)} weeks?</h1>
<p class="sub">Direct-method forecast from open invoices, customer payment history, open bills, payroll, recurring items and the sales pipeline. Base ending cash {_f(b["ending_cash"])}; downside {_f(d["ending_cash"])}; upside {_f(u["ending_cash"])}.</p></div>
<span class="tag">as of {escape(data["as_of"])}</span></div>
<div class="tiles">{tiles}</div>
<section class="card panel-card"><div class="row-head"><h2>Closing cash by week {_info("band")}</h2>
<div class="legend"><span><i class="ln" style="--c:var(--line)"></i>Base</span><span><i class="sw" style="--c:var(--band)"></i>Downside to upside</span><span><i class="dash" style="--c:var(--minl)"></i>Minimum cash</span><span><i class="sw" style="--c:var(--warn)"></i>Draw week</span><span><i class="sw" style="--c:var(--bad)"></i>Breach</span></div></div>
{cash_chart(data)}
<p class="hint">Hover, tap or tab to a week for the numbers.</p></section>
<div class="grid2">
<section class="card panel-card"><div class="row-head"><h2>Revolver balance {_info("revolver")}</h2><div class="legend"><span><i class="sw" style="--c:var(--warn)"></i>Base</span><span><i class="sw" style="--c:var(--me)"></i>Downside</span></div></div>{revolver_chart(data)}<p class="hint">Limit {_f(data["assumptions"]["revolver"]["limit"])}.</p></section>
<section class="card panel-card solid-read"><h2>Weeks to watch</h2><ul class="steps">{"".join(watch)}</ul>
<p class="hint">{"" if recon else "Reconciliation FAILED. "}Every week reconciles exactly {_info("recon")} {"" if not breach_any else "Breach weeks need a decision: cut spending, delay payables or raise the credit limit."}</p></section>
</div>
<section class="card panel-card solid-read"><h2>Scenario endings</h2><div class="scroll"><table><thead><tr><th>Scenario</th><th class="n">Ending cash</th><th class="n">Revolver</th><th class="n">Cash net of revolver</th><th class="n">Lowest cash</th><th class="n">Interest</th></tr></thead><tbody>{rows}</tbody></table></div></section>
"""


GRID_KEYS = {"total_receipts", "total_disbursements", "closing"}


def _grid_table(data: dict, name: str) -> str:
    weeks = data["scenarios"][name]["weeks"]
    rec = sorted({k for w in weeks for k, v in w["receipts"].items() if Decimal(v)})
    dis = sorted({k for w in weeks for k, v in w["disbursements"].items() if Decimal(v)})
    rec, dis = ordered(rec, RECEIPT_ORDER), ordered(dis, DISB_ORDER)
    head = "".join(f'<th class="n">{w["start"][5:]}</th>' for w in weeks)

    def row(lbl, vals, cls="", total=None, flags=None):
        cells = []
        for i, v in enumerate(vals):
            c = "n num"
            if Decimal(v) < 0:
                c += " neg"
            if flags:
                c += flags[i]
            cells.append(f'<td class="{c}">{_f(v)}</td>')
        t = "" if total is None else _f(total)
        return f'<tr class="{cls}"><td>{escape(lbl)}</td>{"".join(cells)}<td class="n num">{t}</td></tr>'

    def sec(t):
        return f'<tr class="sec"><td colspan="{len(weeks) + 2}">{t}</td></tr>'

    def tot(vals):
        return sum((Decimal(v) for v in vals), Decimal(0))

    out = [row("Opening cash", [w["opening"] for w in weeks], "", weeks[0]["opening"]), sec("Receipts")]
    for c in rec:
        vals = [w["receipts"].get(c, "0") for w in weeks]
        out.append(row(label(c), vals, "", tot(vals)))
    vals = [w["total_receipts"] for w in weeks]
    out.append(row("Total receipts", vals, "total", tot(vals)))
    out.append(sec("Disbursements"))
    for c in dis:
        vals = [w["disbursements"].get(c, "0") for w in weeks]
        out.append(row(label(c), vals, "", tot(vals)))
    vals = [w["total_disbursements"] for w in weeks]
    out.append(row("Total disbursements", vals, "total", tot(vals)))
    out.append(sec("Financing and cash"))
    vals = [w["net_flow"] for w in weeks]
    out.append(row("Net cash flow", vals, "", tot(vals)))
    vals = [w["draw"] for w in weeks]
    out.append(row("Revolver draw", vals, "", tot(vals), [" drawc" if Decimal(v) > 0 else "" for v in vals]))
    vals = [w["repay"] for w in weeks]
    out.append(row("Revolver repayment", vals, "", tot(vals)))
    flags = [" flag" if w["breach"] else "" for w in weeks]
    out.append(row("Closing cash", [w["closing"] for w in weeks], "key", weeks[-1]["closing"], flags))
    out.append(row("Revolver balance", [w["revolver_close"] for w in weeks], "", weeks[-1]["revolver_close"]))
    out.append(row("Cash net of revolver", [w["net_cash"] for w in weeks], "", weeks[-1]["net_cash"]))
    return (f'<div data-grid="{name}" {"hidden" if name != "base" else ""}><div class="scroll"><table class="wide">'
            f'<thead><tr><th>{escape(name.capitalize())}, week of</th>{head}<th class="n">Total</th></tr></thead>'
            f'<tbody>{"".join(out)}</tbody></table></div></div>')


def _grid(data: dict) -> str:
    seg = "".join(f'<button type="button" data-scn="{n}" aria-pressed="{"true" if n == "base" else "false"}">{n.capitalize()}</button>' for n in SCENARIOS)
    return f"""
<div class="head"><div><h1>13-week grid</h1><p class="sub">Receipts and disbursements by category, revolver activity and closing cash for each week. Amounts in whole {escape(data["currency"])}. Amber cells are draw weeks; red cells closed below minimum cash.</p></div>
<div class="seg" role="group" aria-label="Scenario">{seg}</div></div>
<section class="card panel-card solid-read">{"".join(_grid_table(data, n) for n in SCENARIOS)}
<p class="hint">Totals: flows are summed; opening is week 1; closing and balances are week {len(data["weeks"])}.</p></section>
"""


def _collections(data: dict) -> str:
    port = data["assumptions"]["ar"]["portfolio"]
    rows = []
    for c in data["collections"]:
        bw = [Decimal(x) for x in c["by_week"]]
        pill = "good" if c["profile"] == "customer" else "warn"
        rows.append(
            f'<tr><td>{escape(c["customer"])}</td><td class="n num">{c["invoices"]}</td><td class="n num">{c["history_n"]}</td>'
            f'<td><span class="pill {pill}">{c["profile"]}</span></td>'
            f'<td class="n num">{_days(c["p25_days_late"])}</td><td class="n num">{_days(c["median_days_late"])}</td><td class="n num">{_days(c["p75_days_late"])}</td>'
            f'<td class="n num">{_f(c["open"])}</td><td class="n num">{_f(c["overdue"])}</td>'
            f'<td class="n num">{fmt(sum(bw[:4], Decimal(0)))}</td><td class="n num">{fmt(sum(bw[4:], Decimal(0)))}</td>'
            f'<td class="n num">{_f(c["after_horizon"])}</td>'
            f'<td class="n num">{_f(c["in_horizon"]["downside"])}</td><td class="n num">{_f(c["in_horizon"]["upside"])}</td></tr>')
    ptxt = ("no payment history was given, so customers without history are expected on their due date"
            if port is None else f'{port["n"]} paid invoices pooled: median {_days(port["median"])}, p25 {_days(port["p25"])}, p75 {_days(port["p75"])} days late')
    total_open = sum((Decimal(c["open"]) for c in data["collections"]), Decimal(0))
    return f"""
<div class="head"><div><h1>Collections by customer</h1><p class="sub">Each customer's expected payment date comes from how late they paid in the past. {len(data["collections"])} customers, {_f(total_open)} open.</p></div></div>
<div class="grid2">
<section class="card panel-card"><h2>How the dates are set {_info("median")}</h2><ol class="steps">
<li>Days late = paid date minus due date, for every paid invoice in the history.</li>
<li>Customers with {data["assumptions"]["ar"]["min_history"]}+ paid invoices use their own median, p25 and p75. Others use the portfolio ({escape(ptxt)}).</li>
<li>Base expects payment at due date + median days late; downside uses p75 (later) and a haircut; upside uses p25 (earlier).</li>
<li>Dates already past move to the as-of date, then roll to the next business day.</li></ol></section>
<section class="card panel-card"><h2>Worked example</h2><p>A customer paid four invoices 2 days early, on time, 3 days late and 10 days late: values -2, 0, 3, 10.</p>
<p class="num">median = (0 + 3) / 2 = 1.5, rounds to 2 days<br>p25 = -2 + 0.75 x (0 - (-2)) = -0.5, rounds to -1<br>p75 = 3 + 0.25 x (10 - 3) = 4.75, rounds to 5</p>
<p>An invoice due 2026-12-10 is expected 2026-12-12 in the base case, a Saturday, so it lands Monday 2026-12-14.</p></section>
</div>
<section class="card panel-card solid-read"><div class="scroll"><table class="wide"><thead><tr><th>Customer</th><th class="n">Open inv.</th><th class="n">History</th><th>Profile {_info("profile")}</th><th class="n">p25</th><th class="n">Median</th><th class="n">p75</th><th class="n">Open</th><th class="n">Overdue</th><th class="n">Weeks 1-4</th><th class="n">Weeks 5-13</th><th class="n">Later</th><th class="n">Downside 13 wk</th><th class="n">Upside 13 wk</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div><p class="hint">Weeks columns are base-case receipts. Days late: negative means early.</p></section>
"""


ACTION_PILL = {"take_discount": "good", "pay_on_due": "flat", "discount_missed_cash": "warn", "discount_expired": "warn",
               "discount_declined_policy": "warn", "held": "bad", "beyond_horizon": "flat"}


def _payables(data: dict) -> str:
    pay = data["payables"]
    s = pay["summary"]
    dc = data["assumptions"]["ap"]["day_count"]
    ex = (annualized_rate(Terms(Decimal(2), 10, 30), dc) * 100).quantize(Decimal("0.1"))
    rows = []
    for b in pay["bills"]:
        rate = f'{b["annualized_rate_pct"]}%' if b["annualized_rate_pct"] else ""
        rows.append(
            f'<tr><td>{escape(b["vendor"])}</td><td class="num">{escape(b["bill_id"])}</td><td>{escape(b["terms"])}</td>'
            f'<td class="num">{b["due_date"]}</td><td><span class="pill {ACTION_PILL[b["action"]]}">{escape(b["action_label"])}</span></td>'
            f'<td class="num">{b["pay_date"] or ""}</td><td class="n num">{b["week"] or ""}</td><td class="n num">{_f(b["pay_amount"])}</td>'
            f'<td class="n num">{_f(b["discount"]) if Decimal(b["discount"]) else ""}</td><td class="n num">{rate}</td></tr>')
    counts = s["counts"]
    tiles = "".join([
        _tile("Discounts taken", _f(s["discounts_taken"]), f'<span class="pill good">{counts.get("take_discount", 0)} bills paid early</span>', "", "disc"),
        _tile("Discounts missed", _f(s["discounts_missed"]), f'<span class="pill warn">{counts.get("discount_missed_cash", 0)} for cash, {counts.get("discount_expired", 0)} expired</span>'),
        _tile("On hold", _f(s["held"]), f'<span class="pill bad">{counts.get("held", 0)} bills not scheduled</span>'),
        _tile("2/10 net 30 is worth", f"{ex}%", f'<span class="note">a year, {dc}-day basis</span>', "solid"),
    ])
    return f"""
<div class="head"><div><h1>Payables plan</h1><p class="sub">Bills are paid on the due date, moved to the previous business day. Early-pay discounts are taken only when cash stays above minimum plus the buffer for the rest of the horizon without borrowing.</p></div></div>
<div class="tiles">{tiles}</div>
<section class="card panel-card"><h2>Why a discount is worth chasing</h2><p class="num">2/10 net 30: pay 98 on day 10 instead of 100 on day 30. Cost of waiting = 2 / 98 x {dc} / 20 = {ex}% a year.</p></section>
<section class="card panel-card solid-read"><div class="scroll"><table class="wide"><thead><tr><th>Vendor</th><th>Bill</th><th>Terms</th><th>Due</th><th>Plan</th><th>Pay date</th><th class="n">Week</th><th class="n">Pay</th><th class="n">Discount</th><th class="n">Annualized</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div></section>
"""


def _variance(data: dict) -> str:
    v = data.get("variance")
    if not v:
        return """
<div class="head"><div><h1>Variance</h1><p class="sub">No prior snapshot was given. Run with <code>--prior snapshot.json --actuals actuals.csv</code> to compare an earlier forecast against what happened.</p></div></div>"""
    rows = []
    for c in v["categories"]:
        var = Decimal(c["total_actual"]) - Decimal(c["total_forecast"])
        good = (var >= 0) == (c["direction"] == "in")
        rows.append(
            f'<tr><td>{escape(label(c["category"]))}</td><td>{"receipt" if c["direction"] == "in" else "payment"}</td>'
            f'<td class="n num">{_f(c["total_forecast"])}</td><td class="n num">{_f(c["total_actual"])}</td>'
            f'<td class="n num"><span class="pill {"good" if good else "bad"}">{fmt(var)}</span></td>'
            f'<td class="n num">{c["mape_pct"] if c["mape_pct"] is not None else "n/a"}</td>'
            f'<td class="n num">{c["wape_pct"] if c["wape_pct"] is not None else "n/a"}</td><td class="n num">{c["zero_actual_weeks"]}</td></tr>')
    weeks = v["weeks"]
    wk_rows = "".join(
        f'<tr><td>{w["index"]}</td><td class="num">{w["start"]}</td><td class="n num">{_f(v["net_forecast"][i])}</td>'
        f'<td class="n num">{_f(v["net_actual"][i])}</td><td class="n num">{fmt(Decimal(v["net_actual"][i]) - Decimal(v["net_forecast"][i]))}</td></tr>'
        for i, w in enumerate(weeks))
    return f"""
<div class="head"><div><h1>Forecast vs actual</h1><p class="sub">Prior forecast as of {v["prior_as_of"]} compared with actual cash through {v["through"]}: {len(weeks)} elapsed week(s), {escape(v["scenario"])} scenario.</p></div>
<span class="tag">net flow MAPE {v["net_mape_pct"] if v["net_mape_pct"] is not None else "n/a"}%</span></div>
<section class="card panel-card solid-read"><h2>By category {_info("mape")} {_info("wape")}</h2><div class="scroll"><table><thead><tr><th>Category</th><th>Type</th><th class="n">Forecast</th><th class="n">Actual</th><th class="n">Variance</th><th class="n">MAPE %</th><th class="n">WAPE %</th><th class="n">Zero-actual weeks</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div><p class="hint">Variance = actual - forecast. Green is favorable (more receipts or fewer payments).</p></section>
<section class="card panel-card solid-read"><h2>Net cash flow by week</h2><div class="scroll"><table><thead><tr><th>Week</th><th>Start</th><th class="n">Forecast</th><th class="n">Actual</th><th class="n">Variance</th></tr></thead><tbody>{wk_rows}</tbody></table></div></section>
"""


LIMITS = [
    "Single currency. No FX conversion.",
    "No tax computation beyond the configured percentages (employer payroll tax on gross, fixed estimated tax payments).",
    "Direct method only: no indirect method, income statement or balance sheet.",
    "Payment timing estimated from history is a heuristic. Customers change behavior, and small histories are noisy.",
    "Holidays come from the config list; no country calendar is built in.",
    "The payables plan is decided once on the base case and held fixed across scenarios.",
    "The bundled demo is synthetic data for a fictional company.",
    "A planning estimate, not financial advice.",
]


def _assumptions(data: dict) -> str:
    a = data["assumptions"]
    rv = a["revolver"]
    sc = "".join(f'<tr><td>{n}</td><td>{s["lateness"]}</td><td class="n num">{s["haircut_pct"]}%</td><td class="n num">{s["pipeline_factor"]}</td></tr>' for n, s in a["scenarios"].items())
    pr = "".join(f'<tr><td>{escape(p["name"])}</td><td>{p["frequency"]}</td><td class="n num">{_f(p["gross"])}</td><td class="n num">{p["employer_tax_pct"]}%</td></tr>' for p in a["payroll"]) or '<tr><td colspan="4">No payroll configured</td></tr>'
    inputs = "".join(f"<dt>{escape(k.replace('_', ' '))}</dt><dd class=\"num\">{v}</dd>" for k, v in a["inputs"].items())
    accts = "".join(f'<dt>{escape(x["account"])}</dt><dd class="num">{_f(x["balance"])}{"" if x["include"] else " (excluded)"}</dd>' for x in data["accounts"])
    return f"""
<div class="head"><div><h1>Assumptions</h1><p class="sub">Every setting that shaped the numbers, read from the config and data files.</p></div></div>
<div class="grid2">
<section class="card panel-card solid-read"><h2>Calendar and cash</h2><dl class="kv">
<dt>As of</dt><dd class="num">{data["as_of"]}</dd><dt>Weeks start</dt><dd>{a["week_start"]}, {a["weeks"]} weeks</dd>
<dt>Receipts on a non-business day</dt><dd>{a["receipt_roll"]}</dd><dt>Payments on a non-business day</dt><dd>{a["payment_roll"]}</dd>
<dt>Holidays</dt><dd class="num">{", ".join(a["holidays"]) or "none"}</dd><dt>Minimum cash</dt><dd class="num">{_f(a["min_cash"])}</dd></dl></section>
<section class="card panel-card solid-read"><h2>Revolver {_info("revolver")}</h2><dl class="kv">
<dt>Enabled</dt><dd>{"yes" if rv["enabled"] else "no"}</dd><dt>Limit</dt><dd class="num">{_f(rv["limit"])}</dd><dt>Rate</dt><dd class="num">{rv["rate_pct"]}% ({rv["day_count"]}-day year)</dd>
<dt>Opening balance</dt><dd class="num">{_f(rv["opening_balance"])}</dd><dt>Draw increment</dt><dd class="num">{_f(rv["draw_increment"])}</dd>
<dt>Auto repay</dt><dd>{"yes" if rv["auto_repay"] else "no"}, above minimum + {_f(rv["repay_cushion"])}</dd></dl></section>
<section class="card panel-card solid-read"><h2>Scenarios</h2><div class="scroll"><table class="fit"><thead><tr><th>Scenario</th><th>Days late</th><th class="n">Haircut</th><th class="n">Sales factor</th></tr></thead><tbody>{sc}</tbody></table></div>
<p class="hint">Haircut applies to open invoices and new sales. The AP plan is fixed from the base case.</p></section>
<section class="card panel-card solid-read"><h2>Payroll</h2><div class="scroll"><table class="fit"><thead><tr><th>Group</th><th>Frequency</th><th class="n">Gross/run</th><th class="n">Tax</th></tr></thead><tbody>{pr}</tbody></table></div></section>
<section class="card panel-card solid-read"><h2>Accounts and inputs {_info("synthetic")}</h2><dl class="kv">{accts}{inputs}
<dt>Pipeline lag shares</dt><dd class="num">{", ".join(a["pipeline_lag"])}</dd><dt>AP</dt><dd>discounts {"on" if a["ap"]["take_discounts"] else "off"}, buffer {_f(a["ap"]["discount_buffer"])}, hold list: {escape(", ".join(a["ap"]["hold_vendors"]) or "none")}</dd></dl></section>
<section class="card panel-card"><h2>Honest limits</h2><ul class="steps">{"".join(f"<li>{escape(x)}</li>" for x in LIMITS)}</ul></section>
</div>
"""


VIEWS = [("overview", "Overview", _overview), ("grid", "13-week grid", _grid), ("collections", "Collections", _collections),
         ("payables", "Payables", _payables), ("variance", "Variance", _variance), ("assumptions", "Assumptions", _assumptions)]


def to_html(data: dict) -> str:
    """Render the report from the dict produced by ``output.to_dict`` (all three scenarios required)."""
    for n in SCENARIOS:
        if n not in data["scenarios"]:
            raise ValueError("the HTML report needs all three scenarios")
    payload = {"tips": TIPS, "band": data["band"],
               "base": [{k: w[k] for k in ("total_receipts", "total_disbursements", "draw", "repay", "revolver_close")}
                        for w in data["scenarios"]["base"]["weeks"]]}
    blob = json.dumps(payload).replace("</", "<\\/")
    sections = "".join(
        f'<section class="view" data-view="{key}" aria-label="{name}"{"" if i == 0 else " hidden"}>{fn(data)}</section>'
        for i, (key, name, fn) in enumerate(VIEWS))
    dock = "".join(f'<button type="button" data-view="{key}">{name}</button>' for key, name, _ in VIEWS)
    company = escape(data["company"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Cash Forecast: {company}</title>
<style>{CSS}</style></head>
<body>
<div class="room" aria-hidden="true"><i class="panel"></i><i class="planner"></i><i class="shelf"></i><i class="window"></i><i class="lamp"></i><i class="sofa"></i><i class="plant"></i><i class="table"></i></div>
<div class="app">
<header class="bar glass"><div class="who"><b>CF</b><span>{company}</span></div>
<div class="mid"><span class="orb" aria-hidden="true"></span>13-week cash forecast as of {escape(data["as_of"])}</div>
<span class="chip" data-tip="synthetic" tabindex="0">{escape(data["currency"])}, {len(data["weeks"])} weeks from {data["weeks"][0]["start"]}</span>
<button class="themebtn" id="theme" type="button" aria-label="Switch between light and dark">{SUN}</button></header>
<main class="stage glass" id="stage">{sections}</main>
</div>
<nav class="dock glass" aria-label="Views">{dock}</nav>
<div class="tip" id="tip" role="tooltip"></div>
<script type="application/json" id="cf-data">{blob}</script>
<script>{SCRIPT}</script>
</body></html>
"""
