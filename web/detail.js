// Catalyst Radar – detail page (design system "Forecast Terminal").
// Uses esc, num, pct, signed, arrow, dirClass, fmtDate, shortDate, relative, daysUntil, timestamp,
// isDecided, isCourt, badge, MINUS, KIND_NAME from app.js.

const APPLICATION = { priority: "priority review", standard: "standard review", resubmission: "resubmission after a rejection", supplement: "supplement to an approval", unknown: "review type unknown" };
const words = (e) => isCourt(e)
  ? { chance: "Chance of a favorable ruling", yes: "Favorable ruling", no: "Unfavorable ruling", date: "Court date", short: "Ruling", chanceHint: "How likely the AI thinks an outcome in the company's favor is." }
  : { chance: "Chance of approval", yes: "FDA says yes", no: "FDA says no", date: "FDA date", short: "FDA", chanceHint: "How likely the AI thinks an FDA approval is." };
const DIRECTION = {
  long: "The AI thinks a favorable outcome is clearly more likely than the market does. Paper-portfolio hypothesis: long.",
  short: "The AI thinks a favorable outcome is clearly less likely than the market does. Paper-portfolio hypothesis: short.",
  none: "Not enough difference to the market. Watch.",
};

const panel = (title, content, meta = "", flush = false) =>
  `<section class="pt-panel"><header class="pt-panel__bar"><span class="pt-panel__title">${title}</span>${meta ? `<span class="pt-panel__meta">${meta}</span>` : ""}</header><div class="${flush ? "pt-panel__body--flush" : "pt-panel__body"}">${content}</div></section>`;
const stat = (label, value, hint, cls = "") =>
  `<div class="pt-stat"><div class="pt-stat__label">${label}</div><div class="pt-stat__row"><span class="pt-stat__value ${cls}">${value}</span></div><div class="pt-stat__hint">${hint}</div></div>`;

function probability(ai, market, legend) {
  const w = Math.max(0, Math.min(100, Math.round(ai)));
  const m = market == null ? null : Math.max(0, Math.min(100, Math.round(market)));
  return `<div class="pt-prob" role="img" aria-label="AI ${w} percent${m == null ? "" : `, market ${m} percent`}">
    <div class="pt-prob__track"><div class="pt-prob__fill" style="width:${w}%"></div>${m == null ? "" : `<div class="pt-prob__market" style="left:${m}%"></div>`}</div>
    <span class="pt-prob__value">${w} %</span>
    <div class="pt-prob__legend">${legend}</div></div>`;
}

// ---------- verdict ----------
function verdictPanel(e) {
  const a = e.ai;
  if (!a) return panel("Verdict", `<p class="pt-muted">The AI has not assessed this event yet.</p>`);
  if (isDecided(e)) {
    const yes = e.status === "decided_yes";
    const text = isCourt(e) ? (yes ? "The case has already ended in the company's favor (ruling or settlement)." : "The case has already ended against the company.")
      : (yes ? "The FDA has already approved." : "The FDA has already rejected (Complete Response Letter).");
    return panel("Verdict", `<p class="kern">${text} Nothing more is expected on the date.</p>
      ${a.reasoning ? `<p class="pt-muted">${esc(a.reasoning)}</p>` : ""}`);
  }
  const key = a.key_point || (a.reasoning || "").split(/(?<=\.)\s/)[0];
  const diff = a.edge == null ? "" : ` · edge <b>${(a.edge > 0 ? "+" : a.edge < 0 ? MINUS : "") + num(Math.abs(a.edge))} pts</b>`;
  return `<section class="pt-panel verdict"><header class="pt-panel__bar"><span class="pt-panel__title">Verdict</span><span class="pt-panel__meta">${isCourt(e) ? esc(e.details?.court || "") : esc(APPLICATION[a.application_type] || "")}</span></header><div class="pt-panel__body">
    <p class="kern">${esc(key)}</p>
    ${probability(a.p_yes, a.market_p, `Bar: ${words(e).chance.toLowerCase()} according to the AI · Line: <b>market ${a.market_p == null ? "–" : pct(a.market_p)}</b>${diff}`)}
    <p>${badge(e)} <span class="pt-muted">${DIRECTION[a.direction] || DIRECTION.none}</span></p>
    <h3 class="label pt-muted">Reasoning</h3><p style="margin-top:var(--space-2)">${esc(a.reasoning)}</p>
    ${a.risks?.length ? `<h3 class="label pt-muted">What could go wrong</h3><ul>${a.risks.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
  </div></section>`;
}

// ---------- chart ----------
let chartSpan = 90;
function chartSvg(e) {
  const all = e.prices || [];
  if (all.length < 5) return `<p class="pt-muted">No price history available.</p>`;
  const from = new Date(Date.parse(DATA.today) - chartSpan * 864e5).toISOString().slice(0, 10);
  const k = all.filter(([d]) => d >= from);
  const a = e.ai;
  const last = k[k.length - 1];
  const now = last[1];
  const show = a && !isDecided(e) && e.date >= last[0];
  const yes = show ? now * (1 + a.move_yes / 100) : null;
  const no = show ? now * (1 + a.move_no / 100) : null;

  const W = 760, H = 300, L = 8, R = 96, T = 20, B = 28;
  const t0 = Date.parse(k[0][0]);
  const tL = Date.parse(last[0]);
  const tE = tL + (show ? Math.max(Date.parse(e.date) - tL, (tL - t0) * 0.28) : 3 * 864e5);
  const values = k.map(([, c]) => c).concat(show ? [yes, no] : []);
  let lo = Math.min(...values), hi = Math.max(...values);
  const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
  const X = (ms) => L + ((ms - t0) / (tE - t0)) * (W - L - R);
  const x = (d) => X(Date.parse(d));
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const line = k.map(([d, c], i) => `${i ? "L" : "M"}${x(d).toFixed(1)},${y(c).toFixed(1)}`).join(" ");
  const area = `${line} L${x(last[0]).toFixed(1)},${H - B} L${x(k[0][0]).toFixed(1)},${H - B} Z`;
  const fmt = (v) => "$" + num(v, 2);
  const grid = [0.25, 0.5, 0.75].map((f) => { const v = lo + (hi - lo) * f; return `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="c-grid"/><text x="${W - R + 6}" y="${y(v) + 4}" class="c-lbl">${fmt(v)}</text>`; }).join("");

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Price history ${esc(e.ticker)}: last ${fmt(now)}${show ? `, about ${fmt(yes)} if yes, about ${fmt(no)} if no` : ""}">
    ${grid}<path d="${area}" class="c-area"/><path d="${line}" class="c-line"/>
    <circle cx="${x(last[0])}" cy="${y(now)}" r="3.5" class="c-dot"/>
    <text x="${x(last[0]) - 6}" y="${y(now) - 10}" text-anchor="end" class="c-lbl strong">${fmt(now)}</text>
    <text x="${L}" y="${H - 8}" class="c-lbl">${shortDate(k[0][0])}</text>`;
  if (show) {
    const xt = X(tE), xj = x(last[0]), yj = y(now);
    svg += `<line x1="${xt}" x2="${xt}" y1="${T}" y2="${H - B}" class="c-event"/>
      <text x="${xt}" y="${H - 8}" text-anchor="middle" class="c-lbl acc">${words(e).short} ${shortDate(e.date)}</text>
      <line x1="${xj}" y1="${yj}" x2="${xt}" y2="${y(yes)}" class="c-yes"/><circle cx="${xt}" cy="${y(yes)}" r="3.5" class="c-yes-dot"/>
      <line x1="${xj}" y1="${yj}" x2="${xt}" y2="${y(no)}" class="c-no"/><circle cx="${xt}" cy="${y(no)}" r="3.5" class="c-no-dot"/>
      <text x="${xt + 6}" y="${y(yes) + 4}" class="c-lbl yes">▲ ${fmt(yes)}</text>
      <text x="${xt + 6}" y="${y(no) + 4}" class="c-lbl no">▼ ${fmt(no)}</text>`;
  }
  svg += `</svg>`;
  const btn = (days, txt) => `<button type="button" class="pt-btn" data-span="${days}" aria-pressed="${chartSpan === days}">${txt}</button>`;
  return `<div class="chart-head"><span class="caption pt-muted">Closing prices${show ? " · dashed: estimated price the day after the event" : ""}</span>
    <div class="seg" role="group" aria-label="Time range">${btn(90, "3 M")}${btn(365, "1 Y")}</div></div>${svg}`;
}
function bindChart(e) {
  document.querySelectorAll("#d-chart .seg button").forEach((b) =>
    b.addEventListener("click", () => {
      chartSpan = Number(b.dataset.span);
      document.getElementById("d-chart").innerHTML = chartSvg(e);
      bindChart(e);
      document.querySelector(`#d-chart .seg button[data-span="${chartSpan}"]`)?.focus();
    }));
}

// ---------- team ----------
function teamPanel(e) {
  const t = e.ai?.team;
  if (!t) return "";
  const list = (xs, cls) => (xs?.length ? `<ul class="${cls}">${xs.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
  const col = (title, b, content) => `<div><div class="label pt-muted">${title}</div>${b?.error ? `<p>Report failed.</p>` : content}</div>`;
  const fin = (f) => `<div class="val"><span class="pt-up">▲ ${signed(f?.move_yes_pct)}</span> <span class="pt-down">▼ ${signed(f?.move_no_pct)}</span></div><p>${esc(f?.summary)}</p><p style="margin-top:var(--space-2)">${esc(f?.priced_in)} ${esc(f?.significance)}</p>`;
  if (t.legal) {
    return panel("Team", `<div class="team team--2">
      ${col("Legal", t.legal, `<div class="val pt-prob-text">${pct(t.legal?.p_favorable)}</div><p>${esc(t.legal?.summary)}</p>${list(t.legal?.strengths, "plus")}${list(t.legal?.warning_signs, "minus")}`)}
      ${col("Financial", t.financial, fin(t.financial))}
    </div>`, "Two specialist agents, one lead");
  }
  const m = t.medical, r = t.regulatory;
  return panel("Team", `<div class="team">
    ${col("Medical", m, `<div class="val pt-prob-text">${pct(m?.p_yes)}</div><p>${esc(m?.summary)}</p>${list(m?.strengths, "plus")}${list(m?.weaknesses, "minus")}`)}
    ${col("Regulatory", r, `<div class="val pt-prob-text">${pct(r?.p_yes)}</div><p>${esc(r?.summary)}</p>${list(r?.warning_signs, "minus")}`)}
    ${col("Financial", t.financial, fin(t.financial))}
  </div>`, "Three specialist agents, one lead");
}

// ---------- market ----------
function marketPanel(e) {
  const s = e.positioning || {};
  const rows = [];
  if (e.implied_move != null) rows.push(`<div><span class="v">±${pct(e.implied_move)}</span><p>Implied move: how much the price is expected to swing until ${shortDate(e.implied_expiry)}, according to options.</p></div>`);
  if (s.calls_oi != null && s.calls_oi + s.puts_oi > 0) {
    const c = (s.calls_oi / (s.calls_oi + s.puts_oi)) * 100;
    rows.push(`<div><span class="v pt-up">${pct(c)}</span><div><div class="split" aria-hidden="true"><span class="a" style="width:${c}%"></span><span class="b" style="width:${100 - c}%"></span></div><p>of open options until ${shortDate(s.expiry)} bet on rising prices (calls), ${pct(100 - c)} on falling prices (puts).</p></div></div>`);
  }
  if (s.short_pct_float != null) {
    const v = s.short_pct_float;
    rows.push(`<div><span class="v">${pct(v, 1)}</span><p>of the float is sold short (bets on falling prices). ${v >= 15 ? "Very high: good news can make the price jump especially hard." : v >= 5 ? "A noticeable share." : "Low."}</p></div>`);
  }
  if (s.analyst_count) {
    const up = s.target_mean && e.price ? (s.target_mean / e.price - 1) * 100 : null;
    rows.push(`<div><span class="v">$${num(s.target_mean, 2)}</span><p>Mean price target of ${num(s.analyst_count)} analysts${up == null ? "" : `, <span class="pt-mono ${dirClass(up)}">${arrow(up)}${signed(up)}</span> vs. today's price`}.</p></div>`);
  }
  rows.push(e.polymarket
    ? `<div><span class="v pt-prob-text">${pct(e.polymarket.yes_pct)}</span><p>Polymarket: ${esc(e.polymarket.question)} <a href="${esc(e.polymarket.url)}" target="_blank" rel="noopener">View market</a></p></div>`
    : `<div><span class="v pt-faint">–</span><p>Polymarket: no matching market (normal for small companies).</p></div>`);
  return panel("Market", `<div class="mood">${rows.join("")}</div>`, "How the market is positioned");
}

// ---------- leverage ----------
function leveragePanel(e) {
  const a = e.ai;
  if (!a || isDecided(e)) return "";
  const short = a.direction === "short";
  const yes = short ? -a.move_yes : a.move_yes;
  const no = short ? -a.move_no : a.move_no;
  const p = a.p_yes / 100;
  const cell = (v) => (v <= -100 ? `<td class="pt-num pt-down">▼ Total loss</td>` : `<td class="pt-num ${dirClass(v)}">${arrow(v)}${signed(v)}<span class="pt-sub">${v >= 0 ? "+" : MINUS}$${num(Math.abs(v * 10))}</span></td>`);
  const rows = [1, 2, 3, 5].map((Lv) => {
    const j = Math.max(Lv * yes, -100), n = Math.max(Lv * no, -100);
    const tl = (j <= -100 ? p : 0) + (n <= -100 ? 1 - p : 0);
    return `<tr><td class="pt-sym">${Lv === 1 ? "none" : Lv + "×"}</td>${cell(j)}${cell(n)}<td class="pt-num ${tl ? "pt-down" : "pt-faint"}">${tl ? "! " + pct(tl * 100) : "–"}</td></tr>`;
  }).join("");
  return `<section class="pt-panel"><header class="pt-panel__bar"><span class="pt-panel__title">Leverage</span><span class="pt-panel__meta">$1,000 paper stake · ${short ? "short" : "long"}</span></header>
    <div class="pt-panel__body--flush"><table class="pt-table"><thead><tr><th>Leverage</th><th style="text-align:right">${words(e).yes}</th><th style="text-align:right">${words(e).no}</th><th style="text-align:right">Total loss</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="pt-panel__body"><p class="caption pt-muted">${a.total_loss_leverage ? `From ${num(a.total_loss_leverage, 1)}× leverage everything is lost in the bad case; the right column shows how likely that is according to the AI. ` : ""}On ${isCourt(e) ? "rulings" : "FDA decisions"} the price jumps overnight. Stop orders and knock-out barriers do not help then.</p></div></section>`;
}

// ---------- court case ----------
function casePanel(e) {
  const d = e.details || {};
  const fin = e.research?.financials || {};
  const mio = (v) => (v == null ? "–" : "$" + num(v / 1e6) + " M");
  const rows = [["Type", KIND_NAME[d.kind] || "Court case"], ["Court", d.court], ["Opponent", d.opponent],
    ["Favorable would be", d.favorable], ["Significance", d.significance], ["Date", d.exact === false ? "approximate (only the month is known)" : "exact"]];
  return panel("Case", `<p class="kern" style="margin-bottom:var(--space-3)">${esc(e.title || "")}</p>
    <table class="pt-table"><tbody>${rows.map(([k, v]) => `<tr><th scope="row" style="width:140px">${k}</th><td>${esc(v || "–")}</td></tr>`).join("")}</tbody></table>
    ${fin.totalCash != null ? `<h3 class="label pt-muted sub">Financial position</h3><p>Cash <span class="pt-mono">${mio(fin.totalCash)}</span>, debt <span class="pt-mono">${mio(fin.totalDebt)}</span>, revenue <span class="pt-mono">${mio(fin.totalRevenue)}</span>.</p>` : ""}
    <p class="caption pt-muted" style="margin-top:var(--space-3)">Found in SEC filings. Court dockets (CourtListener) are not connected yet; the legal agent searches the web instead.</p>`, "From SEC filings");
}

// ---------- trials & research ----------
const STATUS_NAME = { COMPLETED: "completed", ACTIVE_NOT_RECRUITING: "active", RECRUITING: "recruiting", NOT_YET_RECRUITING: "starting soon", TERMINATED: "terminated", WITHDRAWN: "withdrawn", SUSPENDED: "suspended", ENROLLING_BY_INVITATION: "by invitation", UNKNOWN: "unknown" };
function trialsPanel(e) {
  const f = e.research;
  if (!f) return "";
  const st = f.trials || [];
  const table = st.length
    ? `<table class="pt-table"><thead><tr><th>Trial</th><th>Phase</th><th style="text-align:right">Enrolled</th></tr></thead><tbody>${st.slice(0, 8).map((s) =>
        `<tr><td><a href="https://clinicaltrials.gov/study/${esc(s.nct)}" target="_blank" rel="noopener">${esc((s.title || s.nct).slice(0, 64))}</a><span class="pt-sub">${esc(STATUS_NAME[s.status] || s.status || "")}${s.has_results ? " · results posted" : ""}</span></td><td class="pt-mono">${esc((s.phase || "–").replace(/PHASE/g, ""))}</td><td class="pt-num">${s.enrollment ? num(s.enrollment) : "–"}</td></tr>`).join("")}</tbody></table>`
    : `<div class="pt-panel__body"><p class="pt-muted">No trials found for this drug.</p></div>`;
  const crl = f.crls || [];
  const fda = f.fda_history || [];
  const art = f.articles || [];
  const fin = f.financials || {};
  const mio = (v) => (v == null ? "–" : "$" + num(v / 1e6) + " M");
  let rest = `<h3 class="label pt-muted sub">The company's rejection letters</h3>${crl.length ? `<ul>${crl.map((c) => `<li class="pt-mono">${esc(c.date)} · ${esc(String(c.application).replace(/[\[\]']/g, ""))}</li>`).join("")}</ul><p class="caption pt-muted" style="margin-top:var(--space-1)">The regulatory agent read the full text.</p>` : `<p class="pt-muted">None published.</p>`}`;
  if (fda.length) rest += `<h3 class="label pt-muted sub">Previous approvals</h3><ul>${fda.slice(0, 5).map((x) => `<li>${esc(x.products.join(", ") || x.application)} <span class="pt-faint pt-mono">${x.history?.[0]?.date ? esc(x.history[0].date.replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3")) : ""}</span></li>`).join("")}</ul>`;
  if (fin.totalCash != null) rest += `<h3 class="label pt-muted sub">Financial position</h3><p>Cash <span class="pt-mono">${mio(fin.totalCash)}</span>, debt <span class="pt-mono">${mio(fin.totalDebt)}</span>, free cash flow <span class="pt-mono ${dirClass(fin.freeCashflow)}">${mio(fin.freeCashflow)}</span> per year.${fin.freeCashflow < 0 ? ` At this burn rate the cash lasts about <span class="pt-mono">${num(fin.totalCash / -fin.freeCashflow, 1)}</span> years.` : ""}</p>`;
  if (art.length) rest += `<h3 class="label pt-muted sub">Articles</h3><ul class="links">${art.slice(0, 5).map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a><span class="pt-faint">${esc(x.journal || "")} · ${esc(x.date || "")}</span></li>`).join("")}</ul>`;
  return `<section class="pt-panel"><header class="pt-panel__bar"><span class="pt-panel__title">Trials</span><span class="pt-panel__meta">ClinicalTrials.gov · openFDA · PubMed</span></header>
    <div class="pt-panel__body--flush">${table}</div><div class="pt-panel__body">${rest}</div></section>`;
}

// ---------- sources & news ----------
function sourcesPanel(e) {
  const a = e.ai;
  const q = (a?.sources || []).map((x) => (/^https?:/.test(x) ? `<li><a href="${esc(x)}" target="_blank" rel="noopener">${esc(x.replace(/^https?:\/\/(www\.)?/, "").slice(0, 64))}</a></li>` : `<li>${esc(x)}</li>`)).join("");
  const n = (e.news || []).map((x) => `<li><a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.title)}</a><span class="pt-faint">${x.published ? shortDate(x.published) : ""}</span></li>`).join("");
  const h = e.history?.length > 1 ? `<h3 class="label pt-muted sub">Earlier estimates</h3><ul>${e.history.slice().reverse().map((x) => `<li class="pt-mono">${timestamp(x.created_at)} · <span class="pt-prob-text">${pct(x.p)}</span> · market ${x.market_p == null ? "–" : pct(x.market_p)}</li>`).join("")}</ul>` : "";
  return panel("Sources", `${n ? `<h3 class="label pt-muted sub">Headlines</h3><ul class="links">${n}</ul>` : ""}
    ${q ? `<h3 class="label pt-muted sub">The AI's sources</h3><ul class="links">${q}</ul>` : ""}${h}
    <h3 class="label pt-muted sub">Where the date comes from</h3><p class="caption pt-muted">"…${esc((e.snippet || "").slice(0, 240))}…"</p>
    <p style="margin-top:var(--space-2)"><a href="${esc(e.source)}" target="_blank" rel="noopener">Open the SEC filing</a></p>`);
}

function buildDetail(e) {
  const a = e.ai;
  const t = daysUntil(e.date);
  const open = a && !isDecided(e);
  const stats = `<section class="stats" aria-label="Key figures">
    ${stat(words(e).chance, open ? pct(a.p_yes) : "–", words(e).chanceHint, "pt-prob-text")}
    ${stat("Market expects", open && a.market_p != null ? pct(a.market_p) : "–", "This chance is already reflected in the share price.")}
    ${stat("Implied move", e.implied_move != null ? "±" + pct(e.implied_move) : "–", "How much the price swings until after the event, according to options.")}
    ${stat("On average", open ? `${arrow(a.expected_value)}${signed(a.expected_value, 1)}` : "–", "Gain or loss without leverage, weighted by the AI's chance.", open ? dirClass(a.expected_value) : "")}
  </section>`;
  const result = e.result ? panel("Outcome", `<p class="kern">${e.result.outcome ? "Yes" : "No"} on <span class="pt-mono">${shortDate(e.result.decision_date)}</span>. Price afterwards <span class="pt-mono ${dirClass(e.result.reaction_pct)}">${arrow(e.result.reaction_pct)}${signed(e.result.reaction_pct, 1)}</span>.</p>`) : "";
  const subtitle = isCourt(e) ? esc(e.title || "Court date") : a?.drug ? `${esc(a.drug)} for ${esc(a.indication)}` : "Drug not analyzed yet";

  return `<a href="#/" class="pt-btn pt-btn--ghost back" id="d-back">‹ Overview <span class="pt-kbd">Esc</span></a>
    <header class="d-head">
      <h1 class="display" id="d-title" tabindex="-1">${esc(e.company)}<span class="sym">${esc(e.ticker)}</span></h1>
      <p class="title" style="font-weight:400">${subtitle}</p>
      <p class="meta">${words(e).date}${isCourt(e) && e.details?.exact === false ? " (approximate)" : ""} ${fmtDate(e.date, { weekday: "short", month: "short", day: "numeric", year: "numeric" })} · ${isDecided(e) ? "already decided" : relative(t)}${e.original_date ? ` · postponed from ${shortDate(e.original_date)}` : ""}${e.price ? ` · price $${num(e.price, 2)}` : ""}${e.market_cap ? ` · market cap $${num(e.market_cap / 1e9, 1)} bn` : ""} · ${badge(e)}</p>
    </header>
    ${stats}
    <div class="d-grid">
      <div class="d-col">${verdictPanel(e)}${result}${panel("Price", `<div id="d-chart">${chartSvg(e)}</div>`, "Yahoo Finance")}${teamPanel(e)}</div>
      <div class="d-col">${isCourt(e) ? casePanel(e) : ""}${marketPanel(e)}${leveragePanel(e)}${isCourt(e) ? "" : trialsPanel(e)}${sourcesPanel(e)}</div>
    </div>
    <div class="pt-note"><span class="pt-note__tag">Note</span><span>Hypothesis of a program for a paper portfolio. Not investment advice.</span></div>`;
}
