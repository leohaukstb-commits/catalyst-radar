"""SEC EDGAR: finds FDA decision dates (PDUFA) in filings and fetches a company's latest filings.

Official, free APIs. SEC rule: at most 10 requests per second and a contact in the User-Agent.
Set your contact in RADAR_SEC_CONTACT (environment or .env).
"""
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime

CONTACT = os.environ.get("RADAR_SEC_CONTACT", "contact@example.com")
HEADERS = {"User-Agent": f"CatalystRadar/0.1 (private research script; {CONTACT})"}
_last_request = 0.0
_lock = threading.Lock()                 # threads share the 10-requests-per-second limit

MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December")
DATE = rf"(?:{MONTHS})\s+\d{{1,2}},\s+\d{{4}}"
# "PDUFA (target action) date of December 30, 2026" / "PDUFA goal date is ..." / "December 30, 2026 PDUFA"
PDUFA_RE = re.compile(rf"PDUFA[^.;•]{{0,60}}?({DATE})|({DATE})[^.;•]{{0,25}}PDUFA", re.IGNORECASE)
TICKER_RE = re.compile(r"\(([A-Z]{1,5}(?:,\s*[A-Z]{1,5})*)\)")


def get(url: str) -> str:
    global _last_request
    with _lock:
        wait = 0.15 - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.time()
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(4):             # on "too many requests" or server errors: wait and retry
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or attempt == 3:
                raise
            time.sleep(2 * 3 ** attempt)


def to_text(raw_html: str) -> str:
    t = re.sub(r"<[^>]+>", " ", raw_html)
    return re.sub(r"\s+", " ", html.unescape(t))


def _parse_date(s: str) -> str | None:
    try:
        return datetime.strptime(re.sub(r"\s+", " ", s), "%B %d, %Y").date().isoformat()
    except ValueError:
        return None


def search_pdufa_filings(start: date, end: date) -> list[dict]:
    """Full-text search for 'PDUFA' in 8-K/6-K filings within the period."""
    hits_out, offset = [], 0
    while True:
        q = urllib.parse.urlencode({
            "q": '"PDUFA"', "forms": "8-K,6-K", "dateRange": "custom",
            "startdt": start.isoformat(), "enddt": end.isoformat(), "from": offset,
        })
        data = json.loads(get(f"https://efts.sec.gov/LATEST/search-index?{q}"))
        hits = data["hits"]["hits"]
        for h in hits:
            src = h["_source"]
            name = (src.get("display_names") or [""])[0]
            m = TICKER_RE.search(name)
            if not m:
                continue  # no ticker, not tradable
            adsh, filename = h["_id"].split(":", 1)
            cik = src["ciks"][0].lstrip("0")
            hits_out.append({
                "ticker": m.group(1).split(",")[0].strip(),
                "company": re.sub(r"\s*\(.*$", "", name).strip(),
                "cik": cik,
                "filed": src.get("file_date"),
                "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{filename}",
            })
        offset += len(hits)
        if not hits or offset >= data["hits"]["total"]["value"]:
            break
    return hits_out


def pdufa_dates(filing: dict) -> list[dict]:
    """Reads a filing and returns every PDUFA date it mentions, with the text passage."""
    text = to_text(get(filing["url"]))
    found = {}
    for m in PDUFA_RE.finditer(text):
        d = _parse_date(m.group(1) or m.group(2))
        if not d:
            continue
        passage = text[max(0, m.start() - 220): m.end() + 120].strip()
        found.setdefault(d, passage)  # keep the first (usually most concise) passage
    return [{**filing, "event_date": d, "snippet": s} for d, s in found.items()]


def latest_filings(cik: str, count: int = 8) -> list[dict]:
    data = json.loads(get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"))
    r = data["filings"]["recent"]
    out = []
    for i in range(min(count, len(r["accessionNumber"]))):
        acc = r["accessionNumber"][i]
        out.append({
            "accession": acc, "form": r["form"][i], "filed": r["filingDate"][i],
            "description": r["primaryDocDescription"][i],
            "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{r['primaryDocument'][i]}",
        })
    return out
