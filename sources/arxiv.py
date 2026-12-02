"""arXiv Atom API. Free, no key; small yield for this topic but every hit has a
downloadable PDF. arXiv asks for >= 3 s between requests."""

from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from typing import List

import requests

import config

log = logging.getLogger(__name__)
API_URL = "https://export.arxiv.org/api/query"
NAME = "arxiv"
NS = {"a": "http://www.w3.org/2005/Atom"}


class SourceError(Exception):
    pass


def fetch(facet: dict, mode: str, page: int = 1) -> List[dict]:
    terms = " OR ".join(f"all:{t}" for t in facet["terms"])
    query = f"({terms})"
    if facet.get("edu_required"):
        query += " AND (" + " OR ".join(f"all:{t}" for t in config.EDU_QUERY_TERMS) + ")"
    start = 0 if mode == "recent" else (page - 1) * config.RESULTS_PER_PAGE
    time.sleep(3)
    try:
        resp = requests.get(API_URL, params={
            "search_query": query, "start": start, "max_results": config.RESULTS_PER_PAGE,
            "sortBy": "submittedDate", "sortOrder": "descending"},
            timeout=config.REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": config.USER_AGENT})
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except (requests.RequestException, ET.ParseError) as exc:
        raise SourceError(f"arXiv request failed: {exc}")

    out = []
    for e in root.findall("a:entry", NS):
        abs_url = (e.findtext("a:id", default="", namespaces=NS) or "").strip()
        if not abs_url:
            continue
        arxiv_id = re.sub(r"v\d+$", "", abs_url.rsplit("/abs/", 1)[-1])
        published = (e.findtext("a:published", default="", namespaces=NS) or "")[:10]
        out.append({
            "uid": f"arxiv:{arxiv_id}", "source": NAME, "facet": facet["key"],
            "title": " ".join((e.findtext("a:title", default="", namespaces=NS) or "").split()),
            "authors": [(a.findtext("a:name", default="", namespaces=NS) or "").strip() for a in e.findall("a:author", NS)],
            "year": int(published[:4]) if published[:4].isdigit() else None, "date": published,
            "venue": "arXiv preprint", "doi": f"10.48550/arXiv.{arxiv_id}", "url": f"https://arxiv.org/abs/{arxiv_id}",
            "pdf_urls": [f"https://arxiv.org/pdf/{arxiv_id}"], "cited_by": 0,
            "abstract": " ".join((e.findtext("a:summary", default="", namespaces=NS) or "").split()),
        })
    return out
