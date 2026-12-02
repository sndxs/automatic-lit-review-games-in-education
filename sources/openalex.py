"""OpenAlex: peer-reviewed articles, preprints and chapters, restricted to
open-access works so a full-text link is likely to exist.

Without an API key OpenAlex shares a tiny daily budget across everyone on
the same IP, which GitHub-hosted runners will exhaust; set OPENALEX_API_KEY
(free) for reliable daily use. Searches use title_and_abstract.search, NOT
the default search, which also matches full text and returns noise."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import List, Optional

import requests

import config

log = logging.getLogger(__name__)
API_URL = "https://api.openalex.org/works"
NAME = "openalex"


class SourceError(Exception):
    pass


def build_query(facet: dict) -> str:
    terms = " OR ".join(facet["terms"])
    q = f"({terms})"
    if facet.get("edu_required"):
        q += " AND (" + " OR ".join(config.EDU_QUERY_TERMS) + ")"
    return q


def _abstract(inverted: Optional[dict]) -> str:
    if not inverted:
        return ""
    pos = sorted((i, w) for w, idxs in inverted.items() for i in idxs)
    return " ".join(w for _, w in pos)


def fetch(facet: dict, mode: str, page: int = 1) -> List[dict]:
    flt = [
        f"title_and_abstract.search:{build_query(facet)}",
        "type:article|preprint|book-chapter|dissertation",
        "open_access.is_oa:true",
        "language:en",
    ]
    if mode == "recent":
        since = (date.today() - timedelta(days=config.RECENT_WINDOW_DAYS)).isoformat()
        flt.append(f"from_publication_date:{since}")
        sort, page = "publication_date:desc", 1
    else:
        sort = "cited_by_count:desc"
    params = {"filter": ",".join(flt), "sort": sort, "per-page": config.RESULTS_PER_PAGE, "page": page}
    if config.OPENALEX_API_KEY:
        params["api_key"] = config.OPENALEX_API_KEY
    if config.CONTACT_EMAIL:
        params["mailto"] = config.CONTACT_EMAIL

    try:
        resp = requests.get(API_URL, params=params, timeout=config.REQUEST_TIMEOUT_SECONDS,
                            headers={"User-Agent": config.USER_AGENT})
    except requests.RequestException as exc:
        raise SourceError(f"OpenAlex request failed: {exc}")
    if resp.status_code in (402, 403, 429):
        raise SourceError(f"OpenAlex refused the request (HTTP {resp.status_code}) -- daily budget "
                          f"exhausted? Set OPENALEX_API_KEY. {resp.text[:160]}")
    if not resp.ok:
        raise SourceError(f"OpenAlex HTTP {resp.status_code}: {resp.text[:160]}")

    out = []
    for w in resp.json().get("results", []):
        if not w.get("id"):
            continue
        urls: List[str] = []
        for loc in [w.get("best_oa_location")] + list(w.get("locations") or []):
            u = (loc or {}).get("pdf_url")
            if u and u not in urls:
                urls.append(u)
        oa_url = (w.get("open_access") or {}).get("oa_url")
        if oa_url and oa_url not in urls:
            urls.append(oa_url)   # may be a landing page; fulltext.py resolves or rejects it
        out.append({
            "uid": f"openalex:{w['id'].rsplit('/', 1)[-1]}",
            "source": NAME, "facet": facet["key"],
            "title": (w.get("title") or w.get("display_name") or "").strip(),
            "authors": [(a.get("author") or {}).get("display_name", "") for a in (w.get("authorships") or [])
                        if (a.get("author") or {}).get("display_name")],
            "year": w.get("publication_year"), "date": w.get("publication_date") or "",
            "venue": (((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""),
            "doi": w.get("doi") or "", "url": w.get("doi") or w["id"],
            "pdf_urls": urls, "cited_by": w.get("cited_by_count") or 0,
            "abstract": _abstract(w.get("abstract_inverted_index")),
        })
    return out
