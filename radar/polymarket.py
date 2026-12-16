"""Polymarket – READ ONLY (public search, no account, no betting).

Looks for open markets whose question contains the drug name and "FDA" and keeps the yes price.
Most small biotech companies have no matching market; that is normal.
"""
import json
import urllib.parse
import urllib.request


def search(drug: str) -> dict | None:
    name = (drug or "").split("(")[0].split("+")[0].strip()
    if len(name) < 4:
        return None
    q = urllib.parse.urlencode({"q": name, "limit_per_type": 10, "events_status": "active"})
    req = urllib.request.Request(f"https://gamma-api.polymarket.com/public-search?{q}",
                                 headers={"User-Agent": "CatalystRadar/0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    for ev in data.get("events") or []:
        if ev.get("closed"):
            continue
        for m in ev.get("markets") or []:
            question = m.get("question") or ""
            if m.get("closed") or name.lower() not in question.lower() or "fda" not in question.lower():
                continue
            try:
                yes = float(json.loads(m.get("outcomePrices") or "[]")[0]) * 100
            except (ValueError, IndexError, TypeError):
                continue
            return {"question": question, "yes_pct": round(yes, 1), "url": f"https://polymarket.com/event/{ev.get('slug')}"}
    return None
