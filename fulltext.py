"""Obtain and extract the full text of a paper from open-access links only.

A paper counts as "readable" only if a real PDF was downloaded, text could
be extracted, it is long enough to be a paper (not an abstract page or a
scan without a text layer) and it is in English. Anything else raises
FullTextError and the paper stays out of the review. Paywalled content is
never fetched or bypassed; downloaded PDFs stay on disk in papers/ (which is
gitignored) and are never committed.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import urljoin

import requests

import config

log = logging.getLogger(__name__)

_META_PDF = re.compile(
    r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)["\']', re.I)
_META_PDF_REV = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']citation_pdf_url["\']', re.I)
_STOPWORDS = {"the", "and", "of", "to", "in", "a", "is", "that", "for", "with", "was", "were", "are", "as", "by"}


class FullTextError(Exception):
    pass


@dataclass
class FullText:
    text: str
    pages: List[str]
    url: str
    path: str


def _safe_name(uid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", uid)[:120] + ".pdf"


def _get(url: str) -> Optional[requests.Response]:
    try:
        resp = requests.get(url, stream=True, timeout=config.REQUEST_TIMEOUT_SECONDS,
                            headers={"User-Agent": config.USER_AGENT, "Accept": "application/pdf,*/*;q=0.8"},
                            allow_redirects=True)
    except requests.RequestException as exc:
        log.info("  download failed (%s): %s", url, exc)
        return None
    if not resp.ok:
        log.info("  HTTP %s for %s", resp.status_code, url)
        resp.close()
        return None
    return resp


def _read_capped(resp: requests.Response, cap_bytes: int) -> Optional[bytes]:
    declared = resp.headers.get("Content-Length")
    if declared and declared.isdigit() and int(declared) > cap_bytes:
        resp.close()
        return None
    buf = bytearray()
    for chunk in resp.iter_content(65536):
        buf.extend(chunk)
        if len(buf) > cap_bytes:
            resp.close()
            return None
    return bytes(buf)


def _download_pdf(url: str) -> Optional[bytes]:
    """Return PDF bytes, following one `citation_pdf_url` hop from a landing page."""
    cap = config.MAX_DOWNLOAD_MB * 1024 * 1024
    resp = _get(url)
    if resp is None:
        return None
    data = _read_capped(resp, cap)
    if data is None:
        return None
    if data[:5] == b"%PDF-":
        return data
    ctype = resp.headers.get("Content-Type", "").lower()
    if "html" in ctype or data[:1] == b"<":
        html = data[:2_000_000].decode("utf-8", errors="ignore")
        m = _META_PDF.search(html) or _META_PDF_REV.search(html)
        if m:
            second = _get(urljoin(resp.url, m.group(1)))
            if second is not None:
                data2 = _read_capped(second, cap)
                if data2 and data2[:5] == b"%PDF-":
                    return data2
    return None


def _extract_pages(pdf_bytes: bytes) -> List[str]:
    import fitz  # PyMuPDF
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise FullTextError(f"unreadable PDF ({exc})")
    if doc.needs_pass:
        raise FullTextError("PDF is encrypted")
    return [page.get_text("text") for page in doc]


def _looks_english(text: str) -> bool:
    words = re.findall(r"[a-zA-Z']+", text[:60000].lower())
    if len(words) < 500:
        return False
    return sum(1 for w in words if w in _STOPWORDS) / len(words) >= 0.12


def fetch_fulltext(rec: dict, urls: List[str]) -> FullText:
    """Try each url until one yields a usable English full text."""
    if not urls:
        raise FullTextError("no open-access link available")
    config.PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    last_reason = "no link returned a PDF"
    for url in urls:
        data = _download_pdf(url)
        if data is None:
            continue
        try:
            pages = _extract_pages(data)
        except FullTextError as exc:
            last_reason = str(exc)
            continue
        text = "\n".join(pages)
        if len(text) < config.MIN_FULLTEXT_CHARS:
            last_reason = "PDF has too little extractable text (scan or stub)"
            continue
        if not _looks_english(text):
            last_reason = "full text is not English or extracted text is garbled"
            continue
        path = config.PAPERS_DIR / _safe_name(rec["uid"])
        path.write_bytes(data)
        return FullText(text=text, pages=pages, url=url, path=str(path))
    raise FullTextError(last_reason)
