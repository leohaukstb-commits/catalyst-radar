"""Small local web server: serves the dashboard (web/) and the data as JSON (/api/data).

Start:  .venv/bin/python -m radar dashboard   → opens http://127.0.0.1:8777
Only reachable from this computer (127.0.0.1).
"""
import json
import re
import webbrowser
from datetime import date, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import db, results

WEB = Path(__file__).resolve().parent.parent / "web"
PORT = 8777
SUFFIXES = r",?\s+(Inc\.?|Corporation|Corp\.?|N\.V\.|SE|Ltd\.?|Holdings,?\s*Inc\.?|plc)$"
DECIDED = ("decided_yes", "decided_no")


def nice_name(name: str) -> str:
    n = (name or "").strip()
    for _ in range(2):
        n = re.sub(SUFFIXES, "", n, flags=re.IGNORECASE).strip().rstrip(",")
    if n.isupper():
        n = " ".join(w.capitalize() for w in n.split())
    return n


def data() -> dict:
    con = db.connect()
    today = date.today()
    until = (today + timedelta(days=120)).isoformat()
    events = con.execute(
        """SELECT * FROM events
           WHERE (COALESCE(new_date, event_date) BETWEEN ? AND ?)
              OR (status IN ('decided_yes','decided_no') AND event_date >= ?)
           ORDER BY COALESCE(new_date, event_date)""",
        (today.isoformat(), until, (today - timedelta(days=30)).isoformat())).fetchall()
    out = []
    for e in events:
        one = lambda sql, *a: con.execute(sql, a).fetchone()
        q = one("SELECT * FROM quotes WHERE ticker=? ORDER BY day DESC LIMIT 1", e["ticker"])
        m = one("SELECT * FROM implied_moves WHERE event_id=? ORDER BY day DESC LIMIT 1", e["id"])
        md = one("SELECT data FROM mood WHERE event_id=? ORDER BY day DESC LIMIT 1", e["id"])
        rs = one("SELECT data FROM research WHERE event_id=? ORDER BY day DESC LIMIT 1", e["id"])
        pm = one("SELECT * FROM polymarket WHERE event_id=? ORDER BY day DESC LIMIT 1", e["id"])
        res = one("SELECT * FROM results WHERE event_id=?", e["id"])
        history = con.execute("SELECT * FROM ai_estimates WHERE event_id=? ORDER BY id", (e["id"],)).fetchall()
        prices = con.execute("SELECT day, close FROM prices WHERE ticker=? AND day >= ? AND close IS NOT NULL ORDER BY day",
                             (e["ticker"], (today - timedelta(days=370)).isoformat())).fetchall()
        news = con.execute("SELECT title, source, published, link FROM news WHERE ticker=? "
                           "ORDER BY published DESC LIMIT 5", (e["ticker"],)).fetchall()
        research = json.loads(rs["data"]) if rs else None
        if research:   # letters without full text for the dashboard (the full text is only for the AI)
            research["crls"] = [{k: c.get(k) for k in ("date", "application", "type")} for c in (research.get("crls") or [])]
        ai = None
        if history:
            a = history[-1]
            s = json.loads(a["estimate"])
            ai = {k: a[k] for k in ("created_at", "p_yes", "move_yes", "move_no", "confidence", "market_p",
                                    "edge", "direction", "risk", "expected_value", "total_loss_leverage")}
            ai.update({k: s.get(k) for k in ("drug", "indication", "application_type", "key_point", "reasoning",
                                             "team", "risks", "sources")})
        out.append({
            "id": e["id"], "ticker": e["ticker"], "company": nice_name(e["company"]),
            "kind": e["kind"], "title": e["title"], "details": json.loads(e["details"]) if e["details"] else None,
            "date": e["new_date"] or e["event_date"], "original_date": e["event_date"] if e["new_date"] else None,
            "status": e["status"] or "open", "snippet": e["snippet"], "source": e["source_url"],
            "price": q["price"] if q else None, "market_cap": q["market_cap"] if q else None,
            "implied_move": m["implied_pct"] if m else None, "implied_expiry": m["expiry"] if m else None,
            "ai": ai,
            "history": [{"created_at": a["created_at"], "p": a["p_yes"], "market_p": a["market_p"]} for a in history],
            "news": [dict(n) for n in news],
            "polymarket": {"question": pm["question"], "yes_pct": pm["yes_pct"], "url": pm["url"], "day": pm["day"]} if pm else None,
            "result": dict(res) if res else None,
            "positioning": json.loads(md["data"]) if md else None,
            "research": research,
            "prices": [[r["day"], r["close"]] for r in prices],
        })
    last_run = con.execute("SELECT finished FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    ai_updated = con.execute("SELECT MAX(created_at) FROM ai_estimates").fetchone()[0]
    return {"today": today.isoformat(), "data_updated": last_run[0] if last_run else None, "ai_updated": ai_updated,
            "events": out, "scorecard": results.scorecard(con)}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/data":
            try:
                body = json.dumps(data(), ensure_ascii=False).encode()
                self.send_response(200)
            except Exception as ex:  # show errors instead of an empty page
                body = json.dumps({"error": str(ex)}).encode()
                self.send_response(500)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")   # always load the newest files after updates
        super().end_headers()

    def log_message(self, *a):
        pass


def start(open_browser: bool = True) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Dashboard running at {url}  (stop with Ctrl+C)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
