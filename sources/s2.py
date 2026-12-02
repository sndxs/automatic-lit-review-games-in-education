"""Semantic Scholar Graph API: used for (a) snowballing from papers already
included (references, citations, recommendations) and (b) finding an
open-access PDF for a DOI that other sources had no link for."""

from __future__ import annotations

import logging
import time
from typing import List, Optional

import requests

import config

log = logging.getLogger(__name__)
GRAPH = "https://api.semanticscholar.org/graph/v1"
REC = "https://api.semanticscholar.org/recommendations/v1"
FIELDS = "paperId,title,abstract,externalIds,openAccessPdf,year,authors,venue,citationCount,publicationDate"


def _get(url: str, params: dict) -> Optional[dict]:
    headers = {"User-Agent": config.USER_AGENT}
    if config.S2_API_KEY:
        headers["x-api-key"] = config.S2_API_KEY
    for attempt in range(3):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=config.REQUEST_TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            log.warning("Semantic Scholar request failed: %s", exc)
            return None
        if resp.status_code == 429:
            time.sleep(min(int(resp.headers.get("Retry-After", 5)), 20))
            continue
        if not resp.ok:
            return None
        try:
            return resp.json()
        except ValueError:
            return None
    log.info("Semantic Scholar rate-limited; skipping (set S2_API_KEY for reliable snowballing).")
    return None


def paper_to_candidate(p: dict, source: str, facet: str) -> Optional[dict]:
    if not p.get("paperId") or not p.get("title"):
        return None
    doi = (p.get("externalIds") or {}).get("DOI") or ""
    pdf = (p.get("openAccessPdf") or {}).get("url")
    return {
        "uid": f"s2:{p['paperId']}", "source": source, "facet": facet,
        "title": p["title"].strip(), "authors": [a.get("name", "") for a in (p.get("authors") or []) if a.get("name")],
        "year": p.get("year"), "date": p.get("publicationDate") or str(p.get("year") or ""),
        "venue": p.get("venue") or "", "doi": doi,
        "url": f"https://doi.org/{doi}" if doi else f"https://www.semanticscholar.org/paper/{p['paperId']}",
        "pdf_urls": [pdf] if pdf else [], "cited_by": p.get("citationCount") or 0,
        "abstract": p.get("abstract") or "",
    }


def snowball(doi: str, limit: int) -> List[dict]:
    """References, citations and recommendations of the paper with this DOI."""
    paper = _get(f"{GRAPH}/paper/DOI:{doi}", {"fields": "paperId"})
    if not paper or not paper.get("paperId"):
        return []
    pid = paper["paperId"]
    out: List[dict] = []
    refs = _get(f"{GRAPH}/paper/{pid}/references", {"fields": FIELDS, "limit": limit}) or {}
    cits = _get(f"{GRAPH}/paper/{pid}/citations", {"fields": FIELDS, "limit": limit}) or {}
    recs = _get(f"{REC}/papers/forpaper/{pid}", {"fields": FIELDS, "limit": limit}) or {}
    for item, key, relation in ((refs, "citedPaper", "reference"), (cits, "citingPaper", "citation")):
        for d in item.get("data") or []:
            c = paper_to_candidate(d.get(key) or {}, f"snowball-{relation}", "snowball")
            if c:
                out.append(c)
    for p in recs.get("recommendedPapers") or []:
        c = paper_to_candidate(p, "snowball-recommendation", "snowball")
        if c:
            out.append(c)
    return out


def open_access_pdf_for_doi(doi: str) -> List[str]:
    p = _get(f"{GRAPH}/paper/DOI:{doi}", {"fields": "openAccessPdf"})
    url = ((p or {}).get("openAccessPdf") or {}).get("url")
    return [url] if url else []
