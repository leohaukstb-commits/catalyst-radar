"""Catalyst Radar – command line.

  .venv/bin/python -m radar collect           collect everything (SEC → events, prices, options, news, research)
  .venv/bin/python -m radar ai                AI team estimates events of the next 45 days (once per day per event)
        --all          all events up to 120 days ahead
        --new          estimate again even if already estimated today
        --single       one model instead of the team (cheaper)
        --no-web       no web search
        --kind=court   only court events (or --kind=fda)
  .venv/bin/python -m radar polymarket        look up matching Polymarket markets (read only)
  .venv/bin/python -m radar results           record outcomes and update the scorecard
  .venv/bin/python -m radar daily             everything in a row (collect, ai, polymarket, results)
  .venv/bin/python -m radar report            table in the terminal
  .venv/bin/python -m radar dashboard         start the dashboard in the browser (--no-open: don't open it)
"""
import json
import re
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta

from . import court, db, estimate, market, news, polymarket, research, results, sec, team

SEARCH_DAYS_BACK = 150   # search filings of the last ~5 months for PDUFA dates
DAYS_AHEAD = 120         # only events in the next ~4 months
DECIDED = ("decided_yes", "decided_no")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(msg, flush=True)


def collect() -> None:
    con = db.connect()
    run_id = con.execute("INSERT INTO runs(started) VALUES (?)", (now(),)).lastrowid
    con.commit()
    today = date.today()
    until = today + timedelta(days=DAYS_AHEAD)
    errors = 0

    # 1) FDA dates from SEC filings
    log("① SEC: searching filings with PDUFA dates …")
    filings = sec.search_pdufa_filings(today - timedelta(days=SEARCH_DAYS_BACK), today)
    filings.sort(key=lambda f: f["filed"] or "", reverse=True)   # newest filing per company wins
    log(f"   {len(filings)} filings found, reading them …")
    seen = set()
    for f in filings:
        try:
            for t in sec.pdufa_dates(f):
                if not (today.isoformat() <= t["event_date"] <= until.isoformat()):
                    continue
                eid = f"{t['ticker']}|FDA|{t['event_date']}"
                if eid in seen:
                    continue
                seen.add(eid)
                con.execute(
                    """INSERT INTO events(id,ticker,company,cik,kind,event_date,snippet,source_url,filed_date,first_seen,last_seen)
                       VALUES (?,?,?,?,'FDA',?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET snippet=excluded.snippet, source_url=excluded.source_url,
                         filed_date=excluded.filed_date, last_seen=excluded.last_seen""",
                    (eid, t["ticker"], t["company"], t["cik"], t["event_date"], t["snippet"],
                     t["url"], t["filed"], now(), now()))
        except Exception as ex:
            errors += 1
            log(f"   ! {f['ticker']}: {ex}")
    con.commit()
    n_fda = con.execute("SELECT COUNT(*) FROM events WHERE kind='FDA' AND event_date BETWEEN ? AND ?",
                        (today.isoformat(), until.isoformat())).fetchone()[0]
    log(f"   → {n_fda} upcoming FDA dates")

    # 1b) court dates from SEC filings
    log("①b SEC: searching upcoming court dates …")
    try:
        for t in court.collect(today, DAYS_AHEAD, log):
            f = t["filing"]
            key = re.sub(r"[^a-z0-9]+", "-", f"{t['kind']}-{t['opponent']}".lower())[:40]
            eid = f"{f['ticker']}|COURT|{t['date']}|{key}"
            details = {k: t.get(k) for k in ("kind", "court", "opponent", "favorable", "significance", "exact")}
            con.execute(
                """INSERT INTO events(id,ticker,company,cik,kind,event_date,snippet,source_url,filed_date,first_seen,last_seen,title,details)
                   VALUES (?,?,?,?,'COURT',?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET snippet=excluded.snippet, source_url=excluded.source_url,
                     filed_date=excluded.filed_date, last_seen=excluded.last_seen, title=excluded.title, details=excluded.details""",
                (eid, f["ticker"], f["company"], f["cik"], t["date"], t["snippet"], f["url"], f["filed"],
                 now(), now(), t["title"], json.dumps(details, ensure_ascii=False)))
        con.commit()
    except Exception as ex:
        errors += 1
        log(f"   ! court dates: {ex}")
    n_court = con.execute("SELECT COUNT(*) FROM events WHERE kind='COURT' AND event_date BETWEEN ? AND ?",
                          (today.isoformat(), until.isoformat())).fetchone()[0]
    log(f"   → {n_court} upcoming court dates")
    events = con.execute("SELECT * FROM events WHERE event_date BETWEEN ? AND ? ORDER BY event_date",
                         (today.isoformat(), until.isoformat())).fetchall()

    # 2) quotes, news, filings per company
    tickers = sorted({e["ticker"] for e in events})
    log(f"② market data & news for {len(tickers)} companies …")
    quotes = {}
    for tk in tickers:
        try:
            q = market.quote(tk)
            if q:
                quotes[tk] = q
                con.execute("INSERT OR REPLACE INTO quotes VALUES (?,?,?,?,?)",
                            (tk, q["day"], q["price"], q["market_cap"], q["avg_volume"]))
            company = next(e["company"] for e in events if e["ticker"] == tk)
            short = company.split(",")[0].replace(" Inc.", "").replace(" Inc", "")
            court_only = all(e["kind"] == "COURT" for e in events if e["ticker"] == tk)
            for n in news.headlines(f'"{short}" ' + ("(lawsuit OR court OR patent OR trial)" if court_only else "FDA")):
                con.execute("INSERT OR IGNORE INTO news VALUES (?,?,?,?,?,?)",
                            (n["link"], tk, n["published"], n["title"], n["source"], now()))
            cik = next(e["cik"] for e in events if e["ticker"] == tk)
            for fl in sec.latest_filings(cik):
                con.execute("INSERT OR IGNORE INTO filings VALUES (?,?,?,?,?,?)",
                            (fl["accession"], tk, fl["form"], fl["filed"], fl["url"], fl["description"]))
            con.commit()
        except Exception as ex:
            errors += 1
            log(f"   ! {tk}: {ex}")

    # 3) price history and market positioning
    log("③ price history and market positioning …")
    for tk in tickers:
        try:
            for r in market.history(tk):
                con.execute("INSERT OR REPLACE INTO prices VALUES (?,?,?,?)", (tk, r["day"], r["close"], r["volume"]))
            con.commit()
        except Exception as ex:
            errors += 1
            log(f"   ! {tk} history: {ex}")
    for e in events:
        try:
            p = market.positioning(e["ticker"], e["new_date"] or e["event_date"])
            con.execute("INSERT OR REPLACE INTO mood VALUES (?,?,?)", (e["id"], today.isoformat(), json.dumps(p)))
        except Exception as ex:
            errors += 1
            log(f"   ! {e['ticker']} positioning: {ex}")
    con.commit()

    # 4) implied move from options
    log("④ implied move from options …")
    for e in events:
        q = quotes.get(e["ticker"])
        if not q:
            continue
        try:
            m = market.implied_move(e["ticker"], e["event_date"], q["price"])
            if m:
                con.execute("INSERT OR REPLACE INTO implied_moves VALUES (?,?,?,?,?,?,?)",
                            (e["id"], today.isoformat(), m["expiry"], m["strike"], m["straddle"],
                             m["price"], m["implied_pct"]))
        except Exception as ex:
            errors += 1
            log(f"   ! {e['ticker']} options: {ex}")
    con.commit()

    # 5) research data
    log("⑤ research: trials, FDA history, rejection letters, articles, financials …")
    cache = {}

    def once(key, fn, *a):
        if key not in cache:
            try:
                cache[key] = fn(*a)
            except Exception as ex:
                log(f"   ! {key}: {ex}")
                cache[key] = None
        return cache[key]

    for e in con.execute("SELECT * FROM events WHERE COALESCE(new_date, event_date) BETWEEN ? AND ?",
                         (today.isoformat(), until.isoformat())).fetchall():
        if e["kind"] == "COURT":          # court cases: financials only, no trials
            data = {"financials": once(("fin", e["ticker"]), research.financials, e["ticker"])}
        else:
            drug = e["drug"]
            if not drug:
                last = con.execute("SELECT estimate FROM ai_estimates WHERE event_id=? ORDER BY id DESC LIMIT 1", (e["id"],)).fetchone()
                s = json.loads(last["estimate"]) if last else None
                if not s:
                    try:
                        s = estimate.identify_drug(e)
                    except Exception as ex:
                        log(f"   ! {e['ticker']} drug: {ex}")
                        s = {}
                drug = s.get("drug") or None
                con.execute("UPDATE events SET drug=?, indication=? WHERE id=?", (drug, s.get("indication"), e["id"]))
            data = {
                "trials": once(("trials", drug), research.trials, drug) if drug else [],
                "articles": once(("articles", drug), research.articles, drug) if drug else [],
                "fda_history": once(("fda", e["company"]), research.fda_history, e["company"]),
                "crls": once(("crl", e["company"]), research.complete_response_letters, e["company"]),
                "financials": once(("fin", e["ticker"]), research.financials, e["ticker"]),
            }
        con.execute("INSERT OR REPLACE INTO research VALUES (?,?,?)", (e["id"], today.isoformat(), json.dumps(data, ensure_ascii=False)))
        con.commit()
    log(f"   research data for {sum(1 for k in cache if k[0] == 'fin')} companies")

    summary = f"{len(events)} events, {len(quotes)} quotes, {errors} errors"
    con.execute("UPDATE runs SET finished=?, summary=? WHERE id=?", (now(), summary, run_id))
    con.commit()
    log(f"✓ done: {summary}")


def run_ai(all_events: bool = False, again: bool = False, web_search: bool = True, use_team: bool = True,
           kind: str | None = None) -> None:
    con = db.connect()
    today = date.today()
    until = today + timedelta(days=DAYS_AHEAD if all_events else 45)
    # upcoming events + recently passed ones without a known outcome (so the AI finds the outcome)
    events = con.execute("""SELECT * FROM events
        WHERE COALESCE(new_date, event_date) BETWEEN ? AND ?
          AND COALESCE(status, 'open') NOT IN ('decided_yes', 'decided_no')
        ORDER BY COALESCE(new_date, event_date)""",
        ((today - timedelta(days=14)).isoformat(), until.isoformat())).fetchall()
    # decided events without a result and without a known decision date: look them up again
    for e in con.execute("""SELECT e.* FROM events e WHERE e.status IN ('decided_yes','decided_no')
                            AND e.id NOT IN (SELECT event_id FROM results)""").fetchall():
        last = con.execute("SELECT estimate FROM ai_estimates WHERE event_id=? ORDER BY id DESC LIMIT 1",
                           (e["id"],)).fetchone()
        if not last or not json.loads(last["estimate"]).get("decision_date"):
            events.append(e)
    if kind:
        events = [e for e in events if e["kind"] == kind]
    if not again:
        done = {r[0] for r in con.execute("SELECT event_id FROM ai_estimates WHERE created_at >= ?", (today.isoformat(),))}
        events = [e for e in events if e["id"] not in done]
    log(f"AI ({'team' if use_team else 'single'}, {estimate.model_name()}) estimates {len(events)} events …")
    finished = 0
    with ThreadPoolExecutor(max_workers=2 if use_team else 3) as pool:
        jobs = {pool.submit(_in_thread, e, web_search, use_team): e for e in events}
        for f in as_completed(jobs):
            e = jobs[f]
            try:
                r = f.result()
            except Exception as ex:
                log(f"   ! {e['ticker']} {e['event_date']}: {ex}")
                continue
            s, c = r["estimate"], r["calc"]
            con.execute("""INSERT INTO ai_estimates(event_id,created_at,model,price,p_yes,move_yes,move_no,confidence,
                             market_p,edge,direction,risk,expected_value,total_loss_leverage,estimate,meta)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (e["id"], r["created_at"], ("team-" if use_team else "") + estimate.model_name(), r["price"],
                         s["p_yes"], s["move_yes_pct"], s["move_no_pct"], s["confidence"], c["market_p"], c["edge"],
                         c["direction"], c["risk"], c["expected_value"], c["total_loss_leverage"],
                         json.dumps(s, ensure_ascii=False), json.dumps(r["meta"])))
            con.execute("UPDATE events SET status=? WHERE id=?", (s.get("status"), e["id"]))
            if s.get("new_date") and s["new_date"] != e["event_date"]:
                con.execute("UPDATE events SET new_date=? WHERE id=?", (s["new_date"], e["id"]))
                log(f"   ↻ {e['ticker']}: date postponed to {s['new_date']}")
            con.commit()
            finished += 1
            log(f"   ✓ {e['ticker']:<5} {e['event_date']}  p={s['p_yes']:.0f} %  market={c['market_p']}  → {c['direction']}"
                f" ({r['meta'].get('duration_s')} s)")
    log(f"✓ {finished}/{len(events)} estimated")


def _in_thread(e, web_search, use_team=True):
    """One connection per thread (SQLite connections must not be shared between threads)."""
    con = db.connect()
    try:
        return (team if use_team else estimate).run(con, e, web_search)
    finally:
        con.close()


def match_polymarket() -> None:
    con = db.connect()
    today = date.today().isoformat()
    rows = con.execute("""SELECT e.id, e.ticker, a.estimate FROM events e
        JOIN ai_estimates a ON a.id = (SELECT MAX(id) FROM ai_estimates WHERE event_id = e.id)
        WHERE COALESCE(e.new_date, e.event_date) >= ?""", (today,)).fetchall()
    hits = 0
    for r in rows:
        try:
            m = polymarket.search(json.loads(r["estimate"]).get("drug"))
        except Exception as ex:
            log(f"   ! Polymarket {r['ticker']}: {ex}")
            continue
        if m:
            hits += 1
            con.execute("INSERT OR REPLACE INTO polymarket VALUES (?,?,?,?,?)",
                        (r["id"], today, m["question"], m["yes_pct"], m["url"]))
    con.commit()
    log(f"Polymarket: {hits} matching markets for {len(rows)} events")


def update_results() -> None:
    con = db.connect()
    log("Checking outcomes …")
    n = results.record_outcomes(con, log)
    s = results.scorecard(con)
    log(f"   {n} new outcomes · scored: {s['count']} · Brier AI {s['brier_ai']} / base {s['brier_base']}"
        f" · paper portfolio {s['paper_pnl']:+.0f} $ from {s['paper_trades']} signals")


def daily() -> None:
    log(f"===== Daily run {now()} =====")
    for step in (collect, run_ai, match_polymarket, update_results):
        try:
            step()
        except Exception:
            traceback.print_exc()
    log(f"===== End {now()} =====")


def report() -> None:
    con = db.connect()
    today = date.today().isoformat()
    rows = con.execute("""
        SELECT e.event_date, e.new_date, e.status, e.kind, e.ticker, e.company, q.price, q.market_cap, m.implied_pct,
               a.p_yes, a.market_p, a.direction, a.risk
        FROM events e
        LEFT JOIN quotes q ON q.ticker = e.ticker AND q.day = (SELECT MAX(day) FROM quotes WHERE ticker = e.ticker)
        LEFT JOIN implied_moves m ON m.event_id = e.id AND m.day = (SELECT MAX(day) FROM implied_moves WHERE event_id = e.id)
        LEFT JOIN ai_estimates a ON a.id = (SELECT MAX(id) FROM ai_estimates WHERE event_id = e.id)
        WHERE e.event_date >= ? ORDER BY e.event_date""", (today,)).fetchall()
    print(f"{'Date':<12}{'Kind':<7}{'Ticker':<7}{'Company':<32}{'Price':>9}{'Mkt cap':>10}{'Implied':>9}{'AI p':>7}{'Mkt p':>7}  {'Signal':<7}{'Risk'}")
    for r in rows:
        mc = f"{r['market_cap']/1e9:.1f} bn" if r["market_cap"] else "–"
        ip = f"±{r['implied_pct']:.0f} %" if r["implied_pct"] is not None else "–"
        pr = f"{r['price']:.2f}" if r["price"] else "–"
        day = r["event_date"] if not r["new_date"] else "→" + r["new_date"]
        if r["status"] in DECIDED:
            day = "✓ decided" if r["status"] == "decided_yes" else "✗ decided"
        ap = f"{r['p_yes']:.0f}%" if r["p_yes"] else "–"
        mp = f"{r['market_p']:.0f}%" if r["market_p"] is not None else "–"
        print(f"{day:<12}{r['kind']:<7}{r['ticker']:<7}{(r['company'] or '')[:30]:<32}{pr:>9}{mc:>10}{ip:>9}{ap:>7}{mp:>7}  "
              f"{(r['direction'] or '–'):<7}{r['risk'] or '–'}")
    last = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if last:
        print(f"\nLast run: {last['started']} · {last['summary']}")


def main(args: list[str]) -> None:
    cmd = args[0] if args else "collect"
    if cmd == "collect":
        collect()
    elif cmd == "ai":
        kind = next((a.split("=", 1)[1].upper() for a in args if a.startswith("--kind=")), None)
        run_ai(all_events="--all" in args, again="--new" in args, web_search="--no-web" not in args,
               use_team="--single" not in args, kind=kind)
    elif cmd == "polymarket":
        match_polymarket()
    elif cmd == "results":
        update_results()
    elif cmd == "daily":
        daily()
    elif cmd == "report":
        report()
    elif cmd == "dashboard":
        from . import server
        server.start(open_browser="--no-open" not in args)
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        sys.exit(1)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
