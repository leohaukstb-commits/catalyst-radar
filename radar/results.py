"""Self-check: records real outcomes and checks how good the AI's earlier estimates were.

- Outcome: during its daily web search the AI reports "decided_yes" / "decided_no" (with a decision date).
  This becomes a row in `results` as soon as the share price after the decision is known.
- Only the last estimate made BEFORE the decision, while the outcome was still unknown, counts.
- Brier score = (probability − outcome)², lower is better. Compared with a simple base rate.
- Paper portfolio: $1,000 per signal without leverage, profit/loss = price reaction (short: inverted).
"""
import json
from datetime import date, datetime, timedelta

import yfinance as yf

BASE_RATES = {"priority": 76, "standard": 68}
BASE_RATE_OTHER = 72      # average of both when the review type is unclear
COURT_BASE_RATE = 50      # no reliable base rate for court cases
STAKE = 1000.0


def _price_reaction(ticker: str, day: str) -> tuple[float, float] | None:
    """Close on the trading day before the decision and on the trading day after."""
    d = date.fromisoformat(day)
    h = yf.Ticker(ticker).history(start=(d - timedelta(days=7)).isoformat(), end=(d + timedelta(days=7)).isoformat())
    if h.empty:
        return None
    days = [(i.date(), float(c)) for i, c in zip(h.index, h["Close"])]
    before = [c for t, c in days if t < d]
    after = [c for t, c in days if t > d]
    if not before or not after:
        return None          # next trading day not traded yet → try again later
    return before[-1], after[0]


def record_outcomes(con, log=print) -> int:
    new = 0
    pending = con.execute("""SELECT e.* FROM events e
                             WHERE e.status IN ('decided_yes','decided_no')
                               AND e.id NOT IN (SELECT event_id FROM results)""").fetchall()
    for e in pending:
        last = con.execute("SELECT estimate FROM ai_estimates WHERE event_id=? ORDER BY id DESC LIMIT 1",
                           (e["id"],)).fetchone()
        s = json.loads(last["estimate"]) if last else {}
        day = s.get("decision_date") or e["new_date"] or e["event_date"]
        if day > date.today().isoformat():
            continue
        try:
            r = _price_reaction(e["ticker"], day)
        except Exception as ex:
            log(f"   ! {e['ticker']} price: {ex}")
            continue
        if not r:
            continue
        before, after = r
        con.execute("INSERT INTO results VALUES (?,?,?,?,?,?,?)",
                    (e["id"], 1 if e["status"] == "decided_yes" else 0, day, before, after,
                     round((after / before - 1) * 100, 1), datetime.now().isoformat(timespec="seconds")))
        new += 1
        log(f"   ✓ outcome {e['ticker']}: {'yes' if e['status'] == 'decided_yes' else 'no'} "
            f"on {day}, price {(after / before - 1) * 100:+.1f} %")
    con.commit()
    return new


def scorecard(con) -> dict:
    """How good was the AI? Only estimates made before the decision count."""
    cases = []
    for r in con.execute("SELECT r.*, e.ticker, e.company, e.kind FROM results r JOIN events e ON e.id = r.event_id"):
        earlier = con.execute("""SELECT * FROM ai_estimates WHERE event_id=? AND substr(created_at,1,10) < ?
                                 ORDER BY id DESC""", (r["event_id"], r["decision_date"])).fetchall()
        a = next((x for x in earlier
                  if json.loads(x["estimate"]).get("status", "open") in ("open", "delayed")), None)
        if not a:
            continue     # the AI only looked after the decision → does not count
        s = json.loads(a["estimate"])
        base = COURT_BASE_RATE if r["kind"] == "COURT" else BASE_RATES.get(s.get("application_type"), BASE_RATE_OTHER)
        o = r["outcome"]
        pnl = None
        if a["direction"] in ("long", "short"):
            pnl = STAKE * r["reaction_pct"] / 100 * (1 if a["direction"] == "long" else -1)
        cases.append({
            "event_id": r["event_id"], "ticker": r["ticker"], "outcome": o, "date": r["decision_date"],
            "p_ai": a["p_yes"], "p_base": base, "p_market": a["market_p"],
            "brier_ai": round((a["p_yes"] / 100 - o) ** 2, 3),
            "brier_base": round((base / 100 - o) ** 2, 3),
            "direction": a["direction"], "reaction_pct": r["reaction_pct"], "pnl": pnl,
        })
    n = len(cases)
    mean = lambda k: round(sum(c[k] for c in cases) / n, 3) if n else None
    trades = [c for c in cases if c["pnl"] is not None]
    return {
        "count": n,
        "brier_ai": mean("brier_ai"),
        "brier_base": mean("brier_base"),
        "paper_trades": len(trades),
        "paper_pnl": round(sum(c["pnl"] for c in trades), 2) if trades else 0.0,
        "cases": cases,
    }
