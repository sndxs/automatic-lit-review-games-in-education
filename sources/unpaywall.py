"""Unpaywall: finds legal open-access PDFs by DOI. Needs a contact email on
every request, so it is skipped entirely unless CONTACT_EMAIL is set (the
email is never hard-coded or sent anywhere by default)."""

from __future__ import annotations

import logging
from typing import List

import requests

import config

log = logging.getLogger(__name__)


def pdf_urls_for_doi(doi: str) -> List[str]:
    if not (config.CONTACT_EMAIL and doi):
        return []
    try:
        resp = requests.get(f"https://api.unpaywall.org/v2/{doi}", params={"email": config.CONTACT_EMAIL},
                            timeout=config.REQUEST_TIMEOUT_SECONDS, headers={"User-Agent": config.USER_AGENT})
        if not resp.ok:
            return []
        data = resp.json()
    except (requests.RequestException, ValueError):
        return []
    urls: List[str] = []
    for loc in [data.get("best_oa_location")] + list(data.get("oa_locations") or []):
        u = (loc or {}).get("url_for_pdf")
        if u and u not in urls:
            urls.append(u)
    return urls
