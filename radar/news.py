"""Headlines from the Google News RSS feed (free, personal use)."""
import email.utils
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


def headlines(query: str, count: int = 10) -> list[dict]:
    q = urllib.parse.urlencode({"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    req = urllib.request.Request(f"https://news.google.com/rss/search?{q}",
                                 headers={"User-Agent": "CatalystRadar/0.1"})
    for attempt in range(4):             # on "too many requests": wait and retry
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                root = ET.fromstring(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 3:
                raise
            time.sleep(2 * 3 ** attempt)
    out = []
    for item in root.iter("item"):
        pub = item.findtext("pubDate")
        try:
            pub = email.utils.parsedate_to_datetime(pub).date().isoformat() if pub else None
        except (TypeError, ValueError):
            pass
        out.append({"title": item.findtext("title"), "link": item.findtext("link"),
                    "published": pub, "source": item.findtext("source")})
    out.sort(key=lambda x: x["published"] or "", reverse=True)
    return out[:count]
