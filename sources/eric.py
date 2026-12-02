"""ERIC (US Institute of Education Sciences): the main education index.
Free, no key. Many records have a PDF at files.eric.ed.gov; those that do
not simply 404 at download time and are tracked as "no_fulltext"."""

from __future__ import annotations

import logging
from typing import List

import requests

import config

log = logging.getLogger(__name__)
API_URL = "https://api.ies.ed.gov/eric/"
NAME = "eric"


class SourceError(Exception):
    pass


def fetch(facet: dict, mode: str, page: int = 1) -> List[dict]:
    query = "(" + " OR ".join(facet["terms"]) + ")"
    start = 0 if mode == "recent" else (page - 1) * config.RESULTS_PER_PAGE
    params = {
        "search": query, "format": "json", "rows": config.RESULTS_PER_PAGE, "start": start,
        "sort": "publicationdateyear desc",
        "fields": "id,title,author,publicationdateyear,publicationdate,description,source,peerreviewed",
    }
    try:
        resp = requests.get(API_URL, params=params, timeout=config.REQUEST_TIMEOUT_SECONDS,
                            headers={"User-Agent": config.USER_AGENT})
    except requests.RequestException as exc:
        raise SourceError(f"ERIC request failed: {exc}")
    if not resp.ok:
        raise SourceError(f"ERIC HTTP {resp.status_code}: {resp.text[:160]}")
    try:
        docs = resp.json()["response"]["docs"]
    except (ValueError, KeyError) as exc:
        raise SourceError(f"ERIC returned unexpected JSON: {exc}")

    out = []
    for d in docs:
        eid = d.get("id")
        if not eid:
            continue
        out.append({
            "uid": f"eric:{eid}", "source": NAME, "facet": facet["key"],
            "title": (d.get("title") or "").strip(), "authors": d.get("author") or [],
            "year": d.get("publicationdateyear"), "date": str(d.get("publicationdate") or d.get("publicationdateyear") or ""),
            "venue": d.get("source") or "", "doi": "", "url": f"https://eric.ed.gov/?id={eid}",
            "pdf_urls": [f"https://files.eric.ed.gov/fulltext/{eid}.pdf"], "cited_by": 0,
            "abstract": d.get("description") or "",
        })
    return out
