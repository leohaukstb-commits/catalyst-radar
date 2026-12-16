// Catalyst Radar – overview page (design system "Forecast Terminal"). Fetches /api/data.
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const MINUS = "−";
const LOCALE = "en-US";
// numbers with a real minus sign and a space before %
const num = (v, d = 0) => (v == null || Number.isNaN(v) ? "–" : v.toLocaleString(LOCALE, { maximumFractionDigits: d, minimumFractionDigits: d }).replace("-", MINUS));
const pct = (v, d = 0) => (v == null ? "–" : num(Math.round(v * 10 ** d) / 10 ** d, d) + " %");
const signed = (v, d = 0) => (v == null ? "–" : (v > 0 ? "+" : v < 0 ? MINUS : "") + num(Math.abs(v), d) + " %");
const dirClass = (v) => (v > 0 ? "pt-up" : v < 0 ? "pt-down" : "");
const arrow = (v) => (v > 0 ? "▲ " : v < 0 ? "▼ " : "");

let DATA = null;
let filter = "soon";
let query = "";
let kindFilter = "";        // "" = all, "FDA", "COURT"
const isCourt = (e) => e.kind === "COURT";
const KIND_NAME = { patent_case: "Patent case", ptab: "PTAB proceeding", appeal: "Appeal", antitrust: "Antitrust case", class_action: "Class action", regulatory: "Regulatory case", contract_dispute: "Contract dispute", other: "Court case" };

const DAY = 864e5;
const daysUntil = (iso) => Math.round((new Date(iso + "T00:00:00") - new Date(DATA.today + "T00:00:00")) / DAY);
const fmtDate = (iso, opt = { month: "short", day: "numeric" }) => new Date(iso + "T00:00:00").toLocaleDateString(LOCALE, opt);
const shortDate = (iso) => fmtDate(iso);   // "Dec 22"
function relative(t) {
  if (t < 0) return "past";
  if (t === 0) return "today";
  if (t === 1) return "tomorrow";
  return `in ${t} days`;
}
const timestamp = (iso) => (iso ? new Date(iso).toLocaleString(LOCALE, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "never");

const isDecided = (e) => e.status === "decided_yes" || e.status === "decided_no";
const isSignal = (e) => e.ai && ["long", "short"].includes(e.ai.direction) && !isDecided(e);

// signal badge per design system: ▲ Long / ▼ Short / ○ Watch
function badge(e, big = false) {
  const g = big ? " big-badge" : "";
  if (e.status === "decided_yes") return `<span class="pt-badge${g}">✓ ${isCourt(e) ? "Decided favorably" : "Approved"}</span>`;
  if (e.status === "decided_no") return `<span class="pt-badge${g}">✗ ${isCourt(e) ? "Decided unfavorably" : "Rejected"}</span>`;
  if (!e.ai) return `<span class="pt-badge${g}">… Pending</span>`;
  if (e.ai.direction === "long") return `<span class="pt-badge pt-badge--long${g}">▲ Long</span>`;
  if (e.ai.direction === "short") return `<span class="pt-badge pt-badge--short${g}">▼ Short</span>`;
  return `<span class="pt-badge${g}">○ Watch</span>`;
}

function filtered() {
  let ev = DATA.events;
  if (filter === "signals") ev = ev.filter(isSignal);
  else if (filter === "decided") ev = ev.filter(isDecided);
  else if (filter === "soon") ev = ev.filter((e) => !isDecided(e) && daysUntil(e.date) <= 30);
  if (kindFilter) ev = ev.filter((e) => e.kind === kindFilter);
  if (query) {
    const q = query.toLowerCase();
    ev = ev.filter((e) => [e.ticker, e.company, e.ai?.drug, e.ai?.indication, e.title, e.details?.opponent].some((x) => (x || "").toLowerCase().includes(q)));
  }
  return ev;
}

function row(e) {
  const t = daysUntil(e.date);
  const a = e.ai;
  const what = isCourt(e)
    ? `${esc(e.title || "Court date")}${e.details?.exact === false ? " · date approximate" : ""}`
    : a?.drug ? `${esc(a.drug)} · ${esc(a.indication)}` : "Drug not analyzed yet";
  const kindBadge = isCourt(e) ? `<span class="pt-badge kind">§ ${esc(KIND_NAME[e.details?.kind] || "Court")}</span>` : `<span class="pt-badge kind">FDA</span>`;
  const differs = a && a.edge != null && Math.abs(a.edge) >= 10 && !isDecided(e);
  const chance = a && !isDecided(e)
    ? `<span class="pt-prob-text">${pct(a.p_yes)}</span><span class="vs">Market ${a.market_p == null ? "–" : pct(a.market_p)}</span>`
    : `<span class="pt-faint">–</span>`;
  const edge = a && a.edge != null && !isDecided(e)
    ? `<span class="${differs ? "diff" : "pt-muted"}">${differs ? "◆ " : ""}${(a.edge > 0 ? "+" : a.edge < 0 ? MINUS : "") + num(Math.abs(a.edge))} pts</span>` : "–";
  return `<tr>
    <td class="pt-num" style="text-align:left">${shortDate(e.date)}<span class="when ${t >= 0 && t <= 7 && !isDecided(e) ? "soon" : ""}">${isDecided(e) ? "decided" : relative(t)}</span></td>
    <td class="pt-sym hide-sm">${esc(e.ticker)}</td>
    <td class="ev">${kindBadge} <a href="#/e/${encodeURIComponent(e.id)}">${esc(e.company)}</a>${e.original_date ? ' <span class="pt-badge pt-badge--risk">Postponed</span>' : ""}<span class="pt-sub">${what}</span></td>
    <td class="pt-num">${chance}</td>
    <td class="pt-num hide-sm">${edge}</td>
    <td class="pt-num hide-sm">${e.implied_move == null ? "–" : "±" + pct(e.implied_move)}</td>
    <td>${badge(e)}</td>
  </tr>`;
}

function renderList() {
  const list = filtered();
  const target = $("#list");
  if (!DATA.events.length) {
    target.innerHTML = `<div class="state" role="status">No data yet. In the project folder run: <code>.venv/bin/python -m radar daily</code></div>`;
    return;
  }
  if (!list.length) {
    const txt = query ? `Nothing found for "${esc(query)}".`
      : kindFilter && !DATA.events.some((e) => e.kind === kindFilter) ? "No events of this type yet."
      : { signals: "No signal right now. Usually the market has already priced things in correctly; that is the normal case.", decided: "No decisions yet.", soon: "Nothing coming up in the next 30 days." }[filter] || "Nothing found.";
    target.innerHTML = `<div class="state" role="status">${txt}</div>`;
    return;
  }
  target.innerHTML = `<table class="pt-table radar">
    <thead><tr><th>Date</th><th class="hide-sm">Ticker</th><th>Event</th><th style="text-align:right">Chance</th><th class="hide-sm" style="text-align:right">Edge</th><th class="hide-sm" style="text-align:right">Move</th><th>Signal</th></tr></thead>
    <tbody>${list.map(row).join("")}</tbody></table>`;
  target.querySelectorAll("tbody tr").forEach((tr) => tr.addEventListener("click", (ev) => {
    if (ev.target.closest("a")) return;
    tr.querySelector(".ev a")?.click();
  }));
}

function renderHeader() {
  const ev = DATA.events;
  const soon = ev.filter((e) => !isDecided(e) && daysUntil(e.date) <= 30).length;
  const nCourt = ev.filter((e) => isCourt(e) && !isDecided(e)).length;
  const signals = ev.filter(isSignal);
  const decided = ev.filter(isDecided).length;
  $("#s-soon").textContent = soon;
  $("#s-soon-hint").textContent = `FDA decisions and court dates in the next month · ${nCourt} court cases in total`;
  $("#s-signals").textContent = signals.length;
  $("#s-signals-hint").textContent = signals.length ? `${signals.map((e) => e.ticker).join(", ")}: AI clearly differs from the market` : "No signal. The market sees it like the AI.";
  $("#s-decided").textContent = decided;
  const s = DATA.scorecard;
  if (s?.count) {
    const hits = s.cases.filter((c) => (c.p_ai >= 50) === (c.outcome === 1)).length;
    $("#s-score").textContent = `${hits}/${s.count}`;
    $("#s-score-hint").textContent = s.brier_ai < s.brier_base ? "Better than the simple base rate" : "Not better than the base rate yet";
  }
  const ageH = DATA.data_updated ? (Date.now() - Date.parse(DATA.data_updated)) / 36e5 : 99;
  $("#live").className = "pt-live" + (ageH > 26 ? " pt-live--stale" : "");
  $("#live").setAttribute("aria-label", ageH > 26 ? "Data older than a day" : "Data current");
  $("#radar-meta").textContent = `As of ${timestamp(DATA.data_updated)}`;
  $("#updated").textContent = `Data ${timestamp(DATA.data_updated)} · AI ${timestamp(DATA.ai_updated)}`;
  const counts = { soon, signals: signals.length, decided, all: ev.length };
  document.querySelectorAll(".filters [role=tab]").forEach((b) => (b.querySelector(".count").textContent = counts[b.dataset.filter]));
}

// ticker tape: watched stocks with daily change
function renderTape() {
  const seen = new Set();
  const items = [];
  for (const e of DATA.events) {
    if (seen.has(e.ticker) || isDecided(e) || !e.prices || e.prices.length < 2) continue;
    seen.add(e.ticker);
    const [, a] = e.prices[e.prices.length - 2];
    const [, b] = e.prices[e.prices.length - 1];
    const chg = (b / a - 1) * 100;
    items.push(`<span class="pt-tape__item"><span class="pt-tape__sym">${esc(e.ticker)}</span><span class="pt-tape__px">${num(b, 2)}</span><span class="tape__chg ${dirClass(chg)}">${arrow(chg)}${signed(chg, 2)}</span></span>`);
    if (items.length >= 14) break;
  }
  $("#tape").innerHTML = items.join("");
}

function renderScorecard() {
  const s = DATA.scorecard;
  const target = $("#scorecard");
  const next = DATA.events.find((e) => e.ai && !isDecided(e) && daysUntil(e.date) >= 0);
  if (!s || !s.count) {
    target.innerHTML = `<div class="score"><p>No decision evaluated yet. Only what the AI estimated <b>before</b> the decision counts.</p>
      ${next ? `<p class="pt-muted">First possible evaluation: <span class="pt-mono">${esc(next.ticker)}</span> on <span class="pt-mono">${shortDate(next.date)}</span>.</p>` : ""}</div>`;
    return;
  }
  const better = s.brier_ai < s.brier_base;
  target.innerHTML = `<div class="score">
    <p>Error score AI <span class="pt-mono">${num(s.brier_ai, 2)}</span> vs. base rate <span class="pt-mono">${num(s.brier_base, 2)}</span> (lower is better): ${better ? "the AI is closer." : "the AI is not better yet."}</p>
    <p>Paper portfolio: ${s.paper_trades ? `<span class="pt-mono ${dirClass(s.paper_pnl)}">${arrow(s.paper_pnl)}${s.paper_pnl >= 0 ? "+" : MINUS}$${num(Math.abs(s.paper_pnl), 2)}</span> from ${s.paper_trades} signals at $1,000 each, no leverage.` : "no signal yet, so no paper trades."}</p>
    <table class="pt-table score-rows"><thead><tr><th>Ticker</th><th>Outcome</th><th style="text-align:right">AI before</th><th style="text-align:right">Price after</th></tr></thead><tbody>
    ${s.cases.map((c) => `<tr><td class="pt-sym">${esc(c.ticker)}</td><td>${c.outcome ? "Yes" : "No"}</td><td class="pt-num pt-prob-text">${pct(c.p_ai)}</td><td class="pt-num ${dirClass(c.reaction_pct)}">${arrow(c.reaction_pct)}${signed(c.reaction_pct, 1)}</td></tr>`).join("")}
    </tbody></table>
    ${s.count < 20 ? `<p class="pt-muted caption" style="margin-top:var(--space-2)">A firm verdict needs about 20 decisions.</p>` : ""}</div>`;
}

// pages: overview (#/) and detail (#/e/<id>); the browser back button works
let listScroll = 0;
let lastId = null;
function showDetail(id) {
  const e = DATA.events.find((x) => x.id === id);
  if (!e) { location.hash = "#/"; return; }
  if (!$("#page-list").hidden) listScroll = window.scrollY;
  lastId = id;
  $("#page-list").hidden = true;
  const d = $("#page-detail");
  d.hidden = false;
  d.innerHTML = buildDetail(e);
  bindChart(e);
  document.title = `${e.ticker} · ${e.company} · Catalyst Radar`;
  window.scrollTo(0, 0);
  $("#d-title").focus({ preventScroll: true });
}
function showList() {
  $("#page-detail").hidden = true;
  $("#page-list").hidden = false;
  document.title = "Catalyst Radar";
  window.scrollTo(0, listScroll);
  if (lastId) document.querySelector(`.ev a[href="#/e/${CSS.escape(encodeURIComponent(lastId))}"]`)?.focus({ preventScroll: true });
}
function route() {
  if (!DATA) return;
  const m = location.hash.match(/^#\/e\/(.+)$/);
  m ? showDetail(decodeURIComponent(m[1])) : showList();
}
window.addEventListener("hashchange", route);
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape" && !$("#page-detail").hidden) location.hash = "#/";
  if (ev.key === "/" && document.activeElement?.tagName !== "INPUT" && !$("#page-list").hidden) { ev.preventDefault(); $("#search").focus(); }
});

// filter tabs (arrow keys as in the WAI-ARIA pattern)
const tabs = [...document.querySelectorAll('.filters [role="tab"]')];
function select(tab) {
  tabs.forEach((b) => {
    const on = b === tab;
    b.setAttribute("aria-selected", on);
    b.tabIndex = on ? 0 : -1;
    b.classList.toggle("pt-btn--ghost", !on);
  });
  $("#list").setAttribute("aria-labelledby", tab.id);
  filter = tab.dataset.filter;
  renderList();
}
tabs.forEach((b, i) => {
  b.addEventListener("click", () => select(b));
  b.addEventListener("keydown", (ev) => {
    const n = ev.key === "ArrowRight" ? 1 : ev.key === "ArrowLeft" ? -1 : 0;
    if (n) { const z = tabs[(i + n + tabs.length) % tabs.length]; z.focus(); select(z); }
  });
});
document.querySelectorAll(".kindfilter button").forEach((b) => b.addEventListener("click", () => {
  kindFilter = b.dataset.kind;
  document.querySelectorAll(".kindfilter button").forEach((x) => x.setAttribute("aria-pressed", x === b));
  if (DATA) renderList();
}));
$("#search").addEventListener("input", (ev) => { query = ev.target.value.trim(); if (DATA) renderList(); });

// theme: Terminal (dark, default) / Paper (light)
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("radar-theme", t); } catch (e) {}
  const btn = $("#theme");
  btn.textContent = t === "paper" ? "Terminal" : "Paper";
  btn.setAttribute("aria-label", t === "paper" ? "Switch to the dark Terminal theme" : "Switch to the light Paper theme");
}
$("#theme").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "paper" ? "terminal" : "paper"));
setTheme(document.documentElement.dataset.theme || "terminal");

async function load() {
  try {
    const r = await fetch("/api/data", { cache: "no-store" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || r.status);
    DATA = d;
    renderHeader();
    renderTape();
    renderList();
    renderScorecard();
    route();
  } catch (err) {
    $("#updated").textContent = "";
    $("#list").innerHTML = `<div class="state" role="alert">Could not load the data. Is the server running? In the project folder: <code>.venv/bin/python -m radar dashboard</code><br><span class="pt-faint">${esc(err.message)}</span></div>`;
  }
}
load();
