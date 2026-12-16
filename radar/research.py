"""Extra domain data per event – all free, official APIs:

- ClinicalTrials.gov (API v2): clinical trials of the drug (phase, status, enrollment, results, primary outcome)
- openFDA Drugs@FDA: the company's previous approvals and applications
- openFDA CRL database: published Complete Response Letters (rejections) with text
- PubMed (NCBI E-utilities): latest scientific articles on the drug
- Yahoo (yfinance): the company's financial position (cash, debt, revenue, cash flow, ownership)
"""
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request

import yfinance as yf

UA = {"User-Agent": "CatalystRadar/0.1 (private research script)"}


def _json(url: str, attempts: int = 3):
    for a in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None                      # openFDA: "no matches"
            if e.code != 429 or a == attempts - 1:
                raise
            time.sleep(2 * 3 ** a)


def _name(drug: str) -> str:
    """"Lorundrostat (MLS-101)" → "Lorundrostat" """
    return (drug or "").split("(")[0].split("+")[0].split("/")[0].strip()


def trials(drug: str, count: int = 15) -> list[dict]:
    name = _name(drug)
    if len(name) < 3:
        return []
    fields = ("NCTId,BriefTitle,Phase,OverallStatus,EnrollmentCount,HasResults,StartDate,"
              "PrimaryCompletionDate,LeadSponsorName,PrimaryOutcomeMeasure,Condition")
    q = urllib.parse.urlencode({"query.intr": name, "pageSize": count, "fields": fields,
                                "sort": "LastUpdatePostDate:desc"})
    d = _json(f"https://clinicaltrials.gov/api/v2/studies?{q}") or {}
    out = []
    for s in d.get("studies", []):
        p = s.get("protocolSection", {})
        ident, status, design = p.get("identificationModule", {}), p.get("statusModule", {}), p.get("designModule", {})
        outcomes = [o.get("measure") for o in p.get("outcomesModule", {}).get("primaryOutcomes", [])][:2]
        out.append({
            "nct": ident.get("nctId"), "title": ident.get("briefTitle"),
            "phase": "/".join(design.get("phases") or []) or None, "status": status.get("overallStatus"),
            "enrollment": design.get("enrollmentInfo", {}).get("count"),
            "has_results": s.get("hasResults", False),
            "start": status.get("startDateStruct", {}).get("date"),
            "primary_completion": status.get("primaryCompletionDateStruct", {}).get("date"),
            "sponsor": p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name"),
            "conditions": (p.get("conditionsModule", {}).get("conditions") or [])[:3],
            "primary_outcomes": outcomes,
        })
    return out


def fda_history(company: str, count: int = 6) -> list[dict]:
    word = (company or "").split()[0].strip(",.").upper() if company else ""
    if len(word) < 3:
        return []
    q = urllib.parse.urlencode({"search": f"sponsor_name:{word}*", "limit": count})
    d = _json(f"https://api.fda.gov/drug/drugsfda.json?{q}") or {}
    out = []
    for r in d.get("results", []):
        subs = sorted(r.get("submissions", []), key=lambda s: s.get("submission_status_date", ""), reverse=True)
        out.append({
            "application": r.get("application_number"),
            "products": sorted({p.get("brand_name") for p in r.get("products", []) if p.get("brand_name")}),
            "history": [{"type": s.get("submission_type"), "status": s.get("submission_status"),
                         "date": s.get("submission_status_date"), "priority": s.get("review_priority")}
                        for s in subs[:5]],
        })
    return out


def complete_response_letters(company: str, count: int = 3, chars: int = 5000) -> list[dict]:
    """The company's published CRLs. Without staff names; text shortened."""
    word = (company or "").split()[0].strip(",.") if company else ""
    if len(word) < 3:
        return []
    q = urllib.parse.urlencode({"search": f"company_name:{word}", "limit": count})
    d = _json(f"https://api.fda.gov/transparency/crl.json?{q}") or {}
    return [{"date": r.get("letter_date"), "application": r.get("application_number"),
             "type": r.get("letter_type"), "text": (r.get("text") or "")[:chars]}
            for r in d.get("results", [])]


def articles(drug: str, count: int = 8) -> list[dict]:
    name = _name(drug)
    if len(name) < 3:
        return []
    q = urllib.parse.urlencode({"db": "pubmed", "term": name, "retmode": "json", "retmax": count, "sort": "pub_date"})
    ids = (_json(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?{q}") or {}).get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []
    time.sleep(0.4)                              # NCBI: max. 3 requests/second without a key
    s = _json("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&retmode=json&id=" + ",".join(ids)) or {}
    res = s.get("result", {})
    return [{"pmid": i, "title": res[i].get("title"), "journal": res[i].get("fulljournalname"),
             "date": res[i].get("pubdate"), "url": f"https://pubmed.ncbi.nlm.nih.gov/{i}/"}
            for i in ids if i in res]


def financials(ticker: str) -> dict:
    try:
        i = yf.Ticker(ticker).info or {}
    except Exception:
        return {}

    def n(k):
        v = i.get(k)
        return float(v) if isinstance(v, (int, float)) and not math.isnan(v) else None
    return {k: n(k) for k in ("totalCash", "totalDebt", "totalRevenue", "revenueGrowth", "freeCashflow",
                              "operatingCashflow", "sharesOutstanding", "heldPercentInstitutions",
                              "heldPercentInsiders", "beta")} | {"industry": i.get("industry")}
