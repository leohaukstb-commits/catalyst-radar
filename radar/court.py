"""Court dates: finds upcoming rulings, trials and hearings in SEC filings.

How it works:
1. SEC full-text search for typical phrases ("trial is scheduled", "Markman hearing",
   "final written decision" …) in 8-K and 10-Q filings of recent months.
2. From each filing, the passages around those phrases that contain a date.
3. One cheap small-model call per company turns them into structured events: date, type, court,
   opponent, what it is about, what would be favorable for the company, how significant it is.

CourtListener (court dockets) requires a free account with a key; without one, the legal agent
searches the web instead.
"""
import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from . import estimate, sec

SEARCH_TERMS = ['"trial is scheduled"', '"trial is set"', '"Markman hearing"', '"claim construction hearing"',
                '"final written decision"', '"oral argument is scheduled"', '"oral argument is set"',
                '"decision is expected"', '"ruling is expected"', '"hearing is scheduled"']
MAX_HITS_PER_TERM = 100
MAX_COMPANIES = 80                # read at most this many companies per run (newest filings first)
KEYWORD_RE = re.compile(r"trial|Markman|claim construction|final written decision|oral argument|"
                        r"ruling|decision is expected|hearing|verdict|appeal|court|PTAB|ITC", re.IGNORECASE)
DATE_RE = re.compile(rf"(?:{sec.MONTHS})\s+(?:\d{{1,2}},\s+)?\d{{4}}|(?:first|second|third|fourth)\s+quarter\s+of\s+\d{{4}}", re.IGNORECASE)

KINDS = ["patent_case", "ptab", "appeal", "antitrust", "class_action", "regulatory", "contract_dispute", "other"]
SCHEMA = {
    "type": "object",
    "properties": {"events": {"type": "array", "maxItems": 4, "items": {
        "type": "object",
        "properties": {
            "date": {"type": "string", "description": "YYYY-MM-DD; if only the month is known, the 15th of the month"},
            "exact": {"type": "boolean", "description": "true if an exact day is given"},
            "kind": {"type": "string", "enum": KINDS},
            "court": {"type": "string"},
            "opponent": {"type": "string"},
            "title": {"type": "string", "description": "What it is about, 1 short sentence, e.g. \"Patent case against Teva over a generic of X\""},
            "favorable": {"type": "string", "description": "What would be good for the company, 1 short sentence"},
            "significance": {"type": "string", "enum": ["high", "medium", "low"],
                             "description": "How strongly the outcome can move the share price"},
        },
        "required": ["date", "exact", "kind", "court", "opponent", "title", "favorable", "significance"]}}},
    "required": ["events"],
}
SYSTEM = """You read excerpts from filings of US-listed companies and find UPCOMING court dates with a fixed or
approximate date (start of trial, ruling, hearing, PTAB decision, appeal hearing). Only include dates that lie after
today and whose outcome directly affects the company. Leave out past dates, routine deadlines and unclear cases.
Answer briefly in English."""


def search_filings(start: date, end: date) -> list[dict]:
    """All filings containing court phrases, newest first."""
    found = {}
    for term in SEARCH_TERMS:
        offset = 0
        while offset < MAX_HITS_PER_TERM:
            q = urllib.parse.urlencode({"q": term, "forms": "8-K,10-Q", "dateRange": "custom",
                                        "startdt": start.isoformat(), "enddt": end.isoformat(), "from": offset})
            try:
                data = json.loads(sec.get(f"https://efts.sec.gov/LATEST/search-index?{q}"))
            except Exception:
                break                                      # skip this term, the others continue
            hits = data["hits"]["hits"]
            for h in hits:
                src = h["_source"]
                name = (src.get("display_names") or [""])[0]
                m = sec.TICKER_RE.search(name)
                if not m:
                    continue
                adsh, filename = h["_id"].split(":", 1)
                cik = src["ciks"][0].lstrip("0")
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{filename}"
                found.setdefault(url, {"ticker": m.group(1).split(",")[0].strip(), "cik": cik,
                                       "company": re.sub(r"\s*\(.*$", "", name).strip(),
                                       "filed": src.get("file_date"), "url": url})
            offset += len(hits)
            if not hits or offset >= data["hits"]["total"]["value"]:
                break
    return sorted(found.values(), key=lambda f: f["filed"] or "", reverse=True)


def passages(filing: dict, max_passages: int = 4) -> list[str]:
    text = sec.to_text(sec.get(filing["url"]))
    out, last = [], -10_000
    for m in KEYWORD_RE.finditer(text):
        if m.start() - last < 600:
            continue
        window = text[max(0, m.start() - 350): m.end() + 450]
        if not DATE_RE.search(window):
            continue
        out.append(window.strip())
        last = m.start()
        if len(out) >= max_passages:
            break
    return out


def events_for_company(company: dict, texts: list[str], today: date) -> list[dict]:
    prompt = (f"Today is {today.isoformat()}. Company: {company['company']} ({company['ticker']}). "
              f"Excerpts from filings (newest first):\n\n" + "\n\n---\n\n".join(texts[:8]))
    s, _ = estimate.ask(prompt, False, SYSTEM, SCHEMA, small=True)
    return s.get("events", [])


def collect(today: date, days_ahead: int, log=print) -> list[dict]:
    """Returns finished events: company, date, kind, title … and the text passage."""
    filings = search_filings(today - timedelta(days=120), today)
    log(f"   {len(filings)} filings with court phrases, reading the newest per company …")
    per_company = {}
    for f in filings:                                  # read at most 2 filings per company
        if f["ticker"] not in per_company and len(per_company) >= MAX_COMPANIES:
            continue
        per_company.setdefault(f["ticker"], {"company": f, "filings": []})
        if len(per_company[f["ticker"]]["filings"]) < 2:
            per_company[f["ticker"]]["filings"].append(f)

    def one_company(entry):
        texts, source = [], None
        for f in entry["filings"]:
            try:
                p = passages(f)
            except Exception:
                continue
            if p and not source:
                source = f
            texts += p
        if not texts:
            return []
        try:
            found = events_for_company(entry["company"], texts, today)
        except Exception as ex:
            log(f"   ! {entry['company']['ticker']}: {ex}")
            return []
        out = []
        for t in found:
            if not (today.isoformat() < t.get("date", "") <= (today + timedelta(days=days_ahead)).isoformat()):
                continue
            if t.get("significance") == "low":
                continue
            out.append({**t, "filing": source or entry["company"], "snippet": " … ".join(texts)[:900]})
        return out

    result = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for lst in pool.map(one_company, per_company.values()):
            result += lst
    return result
