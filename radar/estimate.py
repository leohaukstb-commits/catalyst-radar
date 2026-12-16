"""AI estimate per event (single model; the team version is in team.py).

The AI only estimates what cannot be calculated: the probability of a "yes" (FDA approval or a favorable
ruling) and the share-price reaction for yes and for no. Everything else (market probability, edge,
direction, risk, leverage limit) is calculated transparently by the program. Every estimate is stored as
its own row and never overwritten, so it can later be checked honestly against the real outcome.
Outputs are model estimates for a paper portfolio, not investment advice.
"""
import json
from datetime import datetime

from . import llm

EDGE_THRESHOLD = 10.0        # a direction needs at least this many points of difference to the market
MIN_EXPECTED_VALUE = 2.0     # and an expected value of at least this many %

SCHEMA = {
    "type": "object",
    "properties": {
        "drug": {"type": "string", "description": "FDA: drug name · COURT: short name of the case"},
        "indication": {"type": "string", "description": "FDA: disease · COURT: court"},
        "application_type": {"type": "string", "enum": ["priority", "standard", "resubmission", "supplement", "unknown"]},
        "p_yes": {"type": "number", "minimum": 1, "maximum": 99,
                  "description": "FDA: probability of approval in % · COURT: probability of a favorable outcome in %"},
        "move_yes_pct": {"type": "number", "description": "estimated share-price reaction on the next trading day if yes / favorable, in %"},
        "move_no_pct": {"type": "number", "description": "estimated share-price reaction on the next trading day if no / unfavorable, in %, usually negative"},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "key_point": {"type": "string", "description": "ONE short sentence: the most important thing about this event"},
        "reasoning": {"type": "string", "description": "2–4 plain sentences"},
        "risks": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "sources": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "status": {"type": "string", "enum": ["open", "delayed", "decided_yes", "decided_no"],
                   "description": "Has the decision already happened, or was the date postponed?"},
        "decision_date": {"type": "string", "description": "Only if already decided: date of the decision YYYY-MM-DD, otherwise empty"},
        "new_date": {"type": "string", "description": "Only if the date was provably postponed: new date YYYY-MM-DD, otherwise empty"},
    },
    "required": ["drug", "indication", "application_type", "p_yes", "move_yes_pct", "move_no_pct", "confidence",
                 "key_point", "reasoning", "risks", "sources", "status", "decision_date", "new_date"],
}

SYSTEM = """You are a sober biotech analyst. For an upcoming FDA decision (PDUFA date) you estimate how likely
approval is and how strongly the stock reacts on the next trading day.

Rules:
- Start from the base rate and deviate only for a concrete reason. Base rates (FDA, first review cycle):
  priority ≈ 76 %, standard ≈ 68 %, novel drugs ≈ 85 %. Resubmissions after a rejection (CRL): the outcome depends
  heavily on the reason (manufacturing issues are usually fixable, missing efficacy evidence is hard).
- Be calibrated: 90 % means you would be right in 9 of 10 such cases. Uncertain → closer to the base rate, confidence "low".
- Market positioning (short interest, puts/calls, analysts, price trend) shows how the market is positioned.
  Take it into account, but it is no proof of the outcome.
- Price reaction: consider company size (market cap) and how important the drug is for the company.
  The implied move from options indicates the order of magnitude.
- Do not make anything up. Use the data provided; you may run at most 3 targeted web searches
  (e.g. earlier rejections, advisory committee, trial results). List the sources you used.
- Check via web search whether the date still holds. If it was postponed, put the new date in "new_date" and
  estimate for the new date. If the decision has already happened, set the status accordingly and give the decision date.
- Write the reasoning in plain, short English that beginners understand.
- You give no buy or sell recommendation, only estimates."""


def _prompt(ev: dict, quote: dict | None, implied: dict | None, headlines: list, filings: list,
            positioning: dict | None = None, trend: dict | None = None) -> str:
    parts = [
        f"Company: {ev['company']} ({ev['ticker']})",
        f"FDA date (PDUFA): {ev['event_date']}",
        f"Passage from the SEC filing of {ev['filed_date']}: \"{ev['snippet']}\"",
        f"Source: {ev['source_url']}",
    ]
    if quote:
        mc = f"${quote['market_cap']/1e9:.2f} bn" if quote.get("market_cap") else "unknown"
        parts.append(f"Share price: ${quote['price']:.2f} · market cap: {mc}")
    if implied:
        parts.append(f"Implied move (options, expiry {implied['expiry']}): ±{implied['implied_pct']} %")
    if trend:
        parts.append(f"Price trend: {trend['d30']:+.1f} % over 30 days, {trend['d90']:+.1f} % over 90 days")
    if positioning:
        p = positioning
        lines = []
        if p.get("short_pct_float") is not None:
            lines.append(f"Short interest: {p['short_pct_float']} % of float (days to cover: {p.get('short_ratio')})")
        if p.get("calls_oi") is not None:
            lines.append(f"Options until {p['expiry']}: open calls {p['calls_oi']:.0f}, open puts {p['puts_oi']:.0f}; "
                         f"traded today calls {p['calls_vol']:.0f}, puts {p['puts_vol']:.0f}")
        if p.get("analyst_count"):
            lines.append(f"Analysts: {p['analyst_count']:.0f}, rating {p.get('analyst_rating')} (1 = buy, 5 = sell), "
                         f"mean target ${p.get('target_mean')} (range {p.get('target_low')}–{p.get('target_high')})")
        if p.get("high_52w"):
            lines.append(f"52-week range: {p.get('low_52w')}–{p.get('high_52w')}")
        if lines:
            parts.append("Market positioning:\n" + "\n".join("- " + x for x in lines))
    if headlines:
        parts.append("Latest headlines:\n" + "\n".join(f"- {n['published']}: {n['title']}" for n in headlines))
    if filings:
        parts.append("Latest SEC filings:\n" + "\n".join(f"- {f['filed']} {f['form']}: {f['description'] or ''}" for f in filings))
    parts.append("If the passage mentions several drugs: this is about the one with exactly this date.")
    return "\n\n".join(parts)


def ask(prompt: str, web_search: bool = True, system: str | None = None, schema: dict | None = None,
        small: bool = False) -> tuple[dict, dict]:
    """One LLM call with a fixed JSON schema (provider chosen in llm.py)."""
    return llm.ask(prompt, web_search, system or SYSTEM, schema or SCHEMA, small=small)


def model_name() -> str:
    return f"{llm.provider()}:{llm.model()}"


def evaluate(s: dict) -> dict:
    """Calculates the transparent figures from the AI estimate."""
    p, yes, no = s["p_yes"], s["move_yes_pct"], s["move_no_pct"]
    market_p = (-no) / (yes - no) * 100 if yes > 0 > no else None
    edge = p - market_p if market_p is not None else None
    ev_long = p / 100 * yes + (1 - p / 100) * no
    decided = s.get("status") in ("decided_yes", "decided_no")
    if (decided or edge is None or s["confidence"] == "low" or abs(edge) < EDGE_THRESHOLD
            or abs(ev_long) < MIN_EXPECTED_VALUE):
        direction = "none"
    else:
        direction = "long" if edge > 0 else "short"
    # bad case for the chosen direction (for "none": long view)
    bad = -yes if direction == "short" else no
    risk = "high" if abs(bad) >= 40 else "medium" if abs(bad) >= 15 else "low"
    return {
        "market_p": round(market_p, 1) if market_p is not None else None,
        "edge": round(edge, 1) if edge is not None else None,
        "expected_value": round(ev_long if direction != "short" else -ev_long, 1),
        "direction": direction,
        "risk": risk,
        "bad_case_pct": round(bad, 1),
        "total_loss_leverage": round(100 / abs(bad), 1) if bad else None,
    }


def run(con, ev, web_search: bool = True) -> dict:
    q = lambda sql, *a: con.execute(sql, a).fetchone()
    quote = q("SELECT * FROM quotes WHERE ticker=? ORDER BY day DESC LIMIT 1", ev["ticker"])
    imp = q("SELECT * FROM implied_moves WHERE event_id=? ORDER BY day DESC LIMIT 1", ev["id"])
    md = q("SELECT data FROM mood WHERE event_id=? ORDER BY day DESC LIMIT 1", ev["id"])
    news = con.execute("SELECT * FROM news WHERE ticker=? ORDER BY published DESC LIMIT 10", (ev["ticker"],)).fetchall()
    fil = con.execute("SELECT * FROM filings WHERE ticker=? ORDER BY filed DESC LIMIT 6", (ev["ticker"],)).fetchall()
    pr = [r["close"] for r in con.execute("SELECT close FROM prices WHERE ticker=? AND close IS NOT NULL ORDER BY day DESC LIMIT 91", (ev["ticker"],))]
    trend = None
    if len(pr) > 30:
        trend = {"d30": (pr[0] / pr[min(21, len(pr) - 1)] - 1) * 100, "d90": (pr[0] / pr[min(63, len(pr) - 1)] - 1) * 100}
    s, meta = ask(_prompt(dict(ev), dict(quote) if quote else None, dict(imp) if imp else None,
                          [dict(n) for n in news], [dict(f) for f in fil],
                          json.loads(md["data"]) if md else None, trend), web_search)
    return {"estimate": s, "calc": evaluate(s), "meta": meta,
            "price": quote["price"] if quote else None, "created_at": datetime.now().isoformat(timespec="seconds")}


def identify_drug(ev) -> dict:
    """Cheap small-model call: read drug and disease from the SEC filing passage."""
    schema = {"type": "object", "properties": {"drug": {"type": "string"}, "indication": {"type": "string"}},
              "required": ["drug", "indication"]}
    prompt = (f"Company: {ev['company']}. FDA date {ev['event_date']}. Passage: \"{ev['snippet']}\"\n"
              "Which drug (active ingredient name, without company name) has exactly this date, and for which disease "
              "(in English, short)? If unclear, return an empty string.")
    s, _ = ask(prompt, False, system="You read company filings and answer briefly.", schema=schema, small=True)
    return s
