"""AI team: specialist agents work in parallel, a lead agent combines their reports.

FDA events:   Medical    – trial evidence: efficacy, safety, trial quality, scientific articles
              Regulatory – FDA side: review type, history, rejection letters, is the date still valid?
              Financial  – market: how much is priced in, reaction to yes/no, company finances
Court events: Legal      – strength of the company's position, procedural history, typical outcomes
              Financial  – how much of the company's value depends on the outcome
Lead          – weighs the reports and produces the final estimate in the standard format (estimate.SCHEMA)

Each agent is its own LLM call (provider chosen in llm.py) with its own role and its own data.
Specialists may run up to 3 web searches each (if the provider supports it); the lead does not search.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import estimate

_COMMON_FDA = """You are part of an analysis team for a private learning tool (paper portfolio, not investment advice).
The topic is an upcoming FDA decision (PDUFA date). Stay sober and calibrated: 90 % means you would be right in
9 of 10 such cases. Do not make anything up. You may run at most 3 targeted web searches.
Write all text in plain, short English that beginners understand."""

_COMMON_COURT = """You are part of an analysis team for a private learning tool (paper portfolio, not investment advice).
The topic is an upcoming court date (ruling, trial, hearing or PTAB decision) of a US-listed company. Stay sober and
calibrated: 90 % means you would be right in 9 of 10 such cases. Do not make anything up. You may run at most
3 targeted web searches. Write all text in plain, short English that beginners understand.
"Favorable" always means: favorable for the company whose stock this is about."""

_CONF = {"type": "string", "enum": ["low", "medium", "high"]}
_SOURCES = {"type": "array", "items": {"type": "string"}, "maxItems": 4}
_LIST = {"type": "array", "items": {"type": "string"}, "maxItems": 3}
_DATE_IF_DECIDED = {"type": "string", "description": "YYYY-MM-DD if already decided, otherwise empty"}
_DATE_IF_DELAYED = {"type": "string", "description": "YYYY-MM-DD if postponed, otherwise empty"}

_FINANCIAL_SCHEMA = {
    "type": "object",
    "properties": {
        "move_yes_pct": {"type": "number", "description": "price reaction if yes / favorable, in %"},
        "move_no_pct": {"type": "number", "description": "price reaction if no / unfavorable, in %"},
        "confidence": _CONF,
        "priced_in": {"type": "string", "description": "1–2 sentences: what does the market already expect?"},
        "significance": {"type": "string", "description": "1 sentence: how much of the company's value depends on this"},
        "financial_position": {"type": "string", "description": "1 sentence"},
        "summary": {"type": "string", "description": "2–3 sentences"},
        "sources": _SOURCES,
    },
    "required": ["move_yes_pct", "move_no_pct", "confidence", "priced_in", "significance",
                 "financial_position", "summary", "sources"],
}

ROLES_FDA = {
    "medical": {
        "title": "Medical",
        "system": _COMMON_FDA + """
Your role: physician and clinical pharmacologist. Judge ONLY the medical data: efficacy (were the primary endpoints
clearly met?), safety/side effects, size and quality of the trials, unmet need (are there alternatives?).
From this, estimate how likely the FDA is to approve from a medical point of view.""",
        "schema": {
            "type": "object",
            "properties": {
                "p_yes": {"type": "number", "minimum": 1, "maximum": 99},
                "confidence": _CONF,
                "summary": {"type": "string", "description": "2–3 sentences"},
                "strengths": _LIST, "weaknesses": _LIST, "sources": _SOURCES,
            },
            "required": ["p_yes", "confidence", "summary", "strengths", "weaknesses", "sources"],
        },
    },
    "regulatory": {
        "title": "Regulatory",
        "system": _COMMON_FDA + """
Your role: expert on FDA approval procedures. Judge ONLY the regulatory side: review type (priority/standard),
the company's previous applications and rejections (read the rejection letters carefully: manufacturing issues are
usually fixable, missing efficacy evidence is hard), advisory committee (AdCom), extensions, comparable cases.
Check via web search whether the date still holds or the decision has already been made.
Base rates for the first review cycle: priority ≈ 76 %, standard ≈ 68 %, novel drugs ≈ 85 %.""",
        "schema": {
            "type": "object",
            "properties": {
                "p_yes": {"type": "number", "minimum": 1, "maximum": 99},
                "confidence": _CONF,
                "application_type": {"type": "string", "enum": ["priority", "standard", "resubmission", "supplement", "unknown"]},
                "status": {"type": "string", "enum": ["open", "delayed", "decided_yes", "decided_no"]},
                "decision_date": _DATE_IF_DECIDED, "new_date": _DATE_IF_DELAYED,
                "summary": {"type": "string", "description": "2–3 sentences"},
                "warning_signs": _LIST, "sources": _SOURCES,
            },
            "required": ["p_yes", "confidence", "application_type", "status", "decision_date", "new_date",
                         "summary", "warning_signs", "sources"],
        },
    },
    "financial": {
        "title": "Financial",
        "system": _COMMON_FDA + """
Your role: biotech equity analyst. Judge ONLY the market side: How important is the drug for the company's value?
How much success is already priced in (price trend, options, short interest, analyst targets)? How strongly does the
stock react on the next trading day to a yes and to a no? What is the financial position (cash, burn, is a capital
raise likely)? You give no buy or sell recommendation.""",
        "schema": _FINANCIAL_SCHEMA,
    },
}

ROLES_COURT = {
    "legal": {
        "title": "Legal",
        "system": _COMMON_COURT + """
Your role: experienced litigator (US patent law, business and antitrust law). Judge ONLY the legal side: How strong is
the company's position? What has happened in the proceedings so far (interim rulings, claim construction, PTAB
institution, lower court)? How do such cases typically end (search for success rates and cite them only with a source)?
Check via web search whether the date still holds, was postponed, the parties settled, or it was already decided.""",
        "schema": {
            "type": "object",
            "properties": {
                "p_favorable": {"type": "number", "minimum": 1, "maximum": 99},
                "confidence": _CONF,
                "status": {"type": "string", "enum": ["open", "delayed", "decided_favorable", "decided_unfavorable", "settled"]},
                "decision_date": _DATE_IF_DECIDED, "new_date": _DATE_IF_DELAYED,
                "summary": {"type": "string", "description": "2–3 sentences"},
                "strengths": _LIST, "warning_signs": _LIST, "sources": _SOURCES,
            },
            "required": ["p_favorable", "confidence", "status", "decision_date", "new_date", "summary",
                         "strengths", "warning_signs", "sources"],
        },
    },
    "financial": {
        "title": "Financial",
        "system": _COMMON_COURT + """
Your role: equity analyst. Judge ONLY the market side: How much of the company's value depends on the outcome
(e.g. revenue of a drug until patent expiry, size of damages compared with the market cap)? How much is already
priced in (price trend, options, short interest, analyst targets)? How strongly does the stock react on the next
trading day to a favorable and to an unfavorable outcome? You give no buy or sell recommendation.""",
        "schema": _FINANCIAL_SCHEMA,
    },
}

LEAD_SYSTEM_FDA = """You lead an analysis team for a private learning tool (paper portfolio, not investment advice).
Three specialists (medical, regulatory, financial) have independently assessed an upcoming FDA decision.
Combine their reports into ONE calibrated estimate:
- The approval probability weighs the medical and regulatory views. If they disagree: who has the stronger evidence?
  Uncertainty → closer to the base rate and confidence "low".
- Take status, date and application type from the regulatory expert unless the evidence clearly says otherwise.
- Usually take the price reaction from the financial expert.
- In the reasoning, say where the team agrees and where not. Plain, short English for beginners.
- You give no buy or sell recommendation, only estimates."""

LEAD_SYSTEM_COURT = """You lead an analysis team for a private learning tool (paper portfolio, not investment advice).
Two specialists (legal, financial) have assessed an upcoming court date of a listed company.
Combine their reports into ONE calibrated estimate in the given format. The fields mean:
- p_yes = probability in % that the outcome is FAVORABLE for the company.
- move_yes_pct / move_no_pct = price reaction on the next trading day for a favorable / unfavorable outcome.
- drug = short name of the case (e.g. "Pitolisant patents vs. AET"), indication = the court, application_type = "unknown".
- status: open / delayed / decided_yes (= already decided favorably) / decided_no (= already decided unfavorably).
  For a settlement: decided_yes if it is favorable for the company, otherwise decided_no.
Uncertainty → closer to 50 % and confidence "low". In the reasoning, say where the team agrees and where not.
Plain, short English for beginners. No buy or sell recommendation, only estimates."""


def _short(obj, chars: int) -> str:
    t = json.dumps(obj, ensure_ascii=False, default=str)
    return t if len(t) <= chars else t[:chars] + " …(truncated)"


def _base_text(ev) -> str:
    date = ev["new_date"] or ev["event_date"]
    if ev["kind"] == "COURT":
        d = json.loads(ev["details"] or "{}")
        return (f"Company: {ev['company']} ({ev['ticker']})\nCourt date: {date}"
                f"{'' if d.get('exact') else ' (approximate, only the month is known)'}\n"
                f"Case: {ev['title']}\nType: {d.get('kind')} · Court: {d.get('court')} · Opponent: {d.get('opponent')}\n"
                f"Favorable for the company would be: {d.get('favorable')}\n"
                f"Passages from SEC filings (as of {ev['filed_date']}): \"{ev['snippet']}\"\nSource: {ev['source_url']}")
    return (f"Company: {ev['company']} ({ev['ticker']})\nFDA date: {date}\n"
            f"Drug: {ev['drug'] or 'unknown'} · Disease: {ev['indication'] or 'unknown'}\n"
            f"Passage from the SEC filing of {ev['filed_date']}: \"{ev['snippet']}\"")


def _gather(con, ev) -> dict:
    q = lambda sql, *a: con.execute(sql, a).fetchone()
    quote = q("SELECT * FROM quotes WHERE ticker=? ORDER BY day DESC LIMIT 1", ev["ticker"])
    imp = q("SELECT * FROM implied_moves WHERE event_id=? ORDER BY day DESC LIMIT 1", ev["id"])
    md = q("SELECT data FROM mood WHERE event_id=? ORDER BY day DESC LIMIT 1", ev["id"])
    rs = q("SELECT data FROM research WHERE event_id=? ORDER BY day DESC LIMIT 1", ev["id"])
    news = [dict(n) for n in con.execute("SELECT published, title FROM news WHERE ticker=? ORDER BY published DESC LIMIT 10", (ev["ticker"],))]
    fil = [dict(f) for f in con.execute("SELECT filed, form, description FROM filings WHERE ticker=? ORDER BY filed DESC LIMIT 8", (ev["ticker"],))]
    pr = [r[0] for r in con.execute("SELECT close FROM prices WHERE ticker=? AND close IS NOT NULL ORDER BY day DESC LIMIT 253", (ev["ticker"],))]
    trend = {f"{n}_trading_days": round((pr[0] / pr[min(n, len(pr) - 1)] - 1) * 100, 1) for n in (21, 63, 252)} if len(pr) > 30 else None
    return {
        "base": _base_text(ev),
        "quote": dict(quote) if quote else None, "implied": dict(imp) if imp else None,
        "positioning": json.loads(md["data"]) if md else None, "research": json.loads(rs["data"]) if rs else {},
        "news": news, "filings": fil, "trend": trend,
    }


def _specialist_prompt(role: str, d: dict) -> str:
    r = d["research"]
    parts = [d["base"]]
    if role == "medical":
        parts += [f"Clinical trials (ClinicalTrials.gov): {_short(r.get('trials', []), 6000)}",
                  f"Latest articles (PubMed): {_short(r.get('articles', []), 2500)}"]
    elif role == "legal":
        parts += [f"Latest SEC filings of the company: {_short(d['filings'], 1500)}"]
    elif role == "regulatory":
        parts += [f"The company's previous FDA applications (Drugs@FDA): {_short(r.get('fda_history', []), 2500)}",
                  f"The company's published rejection letters (CRLs): {_short(r.get('crls', []), 9000)}",
                  f"Latest SEC filings: {_short(d['filings'], 1500)}"]
    else:
        parts += [f"Quote: {_short(d['quote'], 400)}", f"Price trend in %: {_short(d['trend'], 200)}",
                  f"Implied move from options: {_short(d['implied'], 400)}",
                  f"Market positioning (short interest, calls/puts, analysts): {_short(d['positioning'], 1200)}",
                  f"Financial position: {_short(r.get('financials', {}), 800)}"]
    parts.append(f"Latest headlines: {_short(d['news'], 2000)}")
    return "\n\n".join(parts)


def run(con, ev, web_search: bool = True) -> dict:
    d = _gather(con, ev)
    court = ev["kind"] == "COURT"
    roles = ROLES_COURT if court else ROLES_FDA
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {r: pool.submit(estimate.ask, _specialist_prompt(r, d), web_search, roles[r]["system"], roles[r]["schema"])
                for r in roles}
        reports, cost = {}, 0.0
        for r, f in jobs.items():
            try:
                reports[r], meta = f.result()
                cost += meta.get("cost_usd") or 0
            except Exception as ex:          # one failed specialist does not stop the team
                reports[r] = {"error": str(ex)[:200]}

    lead_prompt = (d["base"] + "\n\nThe team's reports:\n" +
                   "\n\n".join(f"[{roles[r]['title']}]\n{json.dumps(b, ensure_ascii=False)}" for r, b in reports.items()) +
                   f"\n\nImplied move from options: {_short(d['implied'], 300)}")
    s, meta = estimate.ask(lead_prompt, False, LEAD_SYSTEM_COURT if court else LEAD_SYSTEM_FDA, estimate.SCHEMA)
    cost += meta.get("cost_usd") or 0
    s["team"] = reports
    return {"estimate": s, "calc": estimate.evaluate(s),
            "meta": {"cost_usd": round(cost, 3), "duration_s": meta.get("duration_s"), "mode": "team"},
            "price": d["quote"]["price"] if d["quote"] else None,
            "created_at": datetime.now().isoformat(timespec="seconds")}
