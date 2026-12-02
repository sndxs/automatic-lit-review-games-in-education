"""Durable, diff-friendly state for the review, kept in git (data/).

Why not SQLite as in the TTX project: GitHub Actions runners are wiped after
every run, so state has to be committed, and one-JSON-line-per-record plus
one notes file per included paper gives readable diffs in the repo history.

Record statuses
  queued       passed the pre-screen; waiting for its full text to be read
  no_fulltext  no usable open-access full text (yet); retried a few times
  included     full text read, judged relevant; verified notes in data/notes/
  excluded     full text read, judged not relevant (reason kept on the record)
"""

from __future__ import annotations

import csv
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

import config

STATUSES = ("queued", "no_fulltext", "included", "excluded")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_title(title: str) -> str:
    text = unicodedata.normalize("NFKD", title or "")
    return re.sub(r"[^a-z0-9]", "", text.lower())


def norm_doi(doi: str) -> str:
    doi = (doi or "").strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return doi


def new_record(**kw) -> dict:
    rec = {
        "uid": "", "source": "", "facet": "", "title": "", "authors": [], "year": None,
        "date": "", "venue": "", "doi": "", "url": "", "pdf_urls": [], "cited_by": 0,
        "status": "queued", "reason": "", "tries": 0, "tried_urls": [], "last_tried": "",
        "first_seen": now_iso(), "read_at": "", "bibkey": "",
    }
    rec.update(kw)
    rec["doi"] = norm_doi(rec["doi"])
    return rec


class Store:
    def __init__(self) -> None:
        self.records: Dict[str, dict] = {}
        self.state: dict = {"backfill_pages": {}, "last_content_update": "", "last_run": ""}
        self.sections: dict = {}
        self._by_doi: Dict[str, str] = {}
        self._by_title: Dict[str, str] = {}
        self.load()

    # -- persistence ---------------------------------------------------------
    def load(self) -> None:
        if config.RECORDS_PATH.exists():
            with open(config.RECORDS_PATH, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        rec = json.loads(line)
                        self.records[rec["uid"]] = rec
        if config.STATE_PATH.exists():
            self.state.update(json.loads(config.STATE_PATH.read_text(encoding="utf-8")))
        if config.SECTIONS_PATH.exists():
            self.sections = json.loads(config.SECTIONS_PATH.read_text(encoding="utf-8"))
        self._reindex()

    def _reindex(self) -> None:
        self._by_doi, self._by_title = {}, {}
        for uid, rec in self.records.items():
            self._index_one(rec)

    def _index_one(self, rec: dict) -> None:
        if rec.get("doi"):
            self._by_doi[rec["doi"]] = rec["uid"]
        nt = norm_title(rec.get("title", ""))
        if len(nt) >= 20:
            self._by_title[nt] = rec["uid"]

    def save(self) -> None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = config.RECORDS_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            for uid in sorted(self.records):
                f.write(json.dumps(self.records[uid], ensure_ascii=False, sort_keys=True) + "\n")
        os.replace(tmp, config.RECORDS_PATH)
        config.STATE_PATH.write_text(
            json.dumps(self.state, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        config.SECTIONS_PATH.write_text(
            json.dumps(self.sections, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    # -- records -------------------------------------------------------------
    def find_existing(self, rec: dict) -> Optional[dict]:
        if rec["uid"] in self.records:
            return self.records[rec["uid"]]
        if rec.get("doi") and rec["doi"] in self._by_doi:
            return self.records[self._by_doi[rec["doi"]]]
        nt = norm_title(rec.get("title", ""))
        if len(nt) >= 20 and nt in self._by_title:
            return self.records[self._by_title[nt]]
        return None

    def add(self, rec: dict) -> None:
        self.records[rec["uid"]] = rec
        self._index_one(rec)

    def merge_urls(self, existing: dict, rec: dict) -> bool:
        """A duplicate found via another source may bring new full-text links."""
        added = False
        for url in rec.get("pdf_urls", []):
            if url and url not in existing["pdf_urls"]:
                existing["pdf_urls"].append(url)
                added = True
        if not existing.get("doi") and rec.get("doi"):
            existing["doi"] = rec["doi"]
            self._by_doi[rec["doi"]] = existing["uid"]
        existing["cited_by"] = max(existing.get("cited_by", 0), rec.get("cited_by", 0))
        return added

    def by_status(self, *statuses: str) -> List[dict]:
        return [r for r in self.records.values() if r["status"] in statuses]

    # -- notes ---------------------------------------------------------------
    def save_notes(self, bibkey: str, notes: dict) -> None:
        config.NOTES_DIR.mkdir(parents=True, exist_ok=True)
        (config.NOTES_DIR / f"{bibkey}.json").write_text(
            json.dumps(notes, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    def load_notes(self, bibkey: str) -> Optional[dict]:
        path = config.NOTES_DIR / f"{bibkey}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def all_notes(self) -> List[dict]:
        out = []
        if config.NOTES_DIR.exists():
            for path in sorted(config.NOTES_DIR.glob("*.json")):
                out.append(json.loads(path.read_text(encoding="utf-8")))
        return out

    def taken_bibkeys(self) -> set:
        return {r["bibkey"] for r in self.records.values() if r.get("bibkey")}

    # -- exports -------------------------------------------------------------
    def export_csv(self) -> None:
        cols = ["status", "reason", "title", "authors", "year", "venue", "doi", "url",
                "source", "facet", "cited_by", "tries", "first_seen", "read_at", "bibkey"]
        rows = sorted(self.records.values(), key=lambda r: (r["status"], r.get("first_seen", "")), reverse=False)
        with open(config.CANDIDATES_CSV, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            for r in rows:
                writer.writerow([
                    "; ".join(r[c]) if isinstance(r.get(c), list) else r.get(c, "") for c in cols])


def make_bibkey(rec: dict, taken: Iterable[str]) -> str:
    taken = set(taken)
    first = (rec.get("authors") or ["anon"])[0]
    surname = first.split(",")[0] if "," in first else first.split()[-1]
    surname = re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", surname).lower()) or "anon"
    stop = {"the", "a", "an", "of", "on", "in", "for", "and", "to", "with", "using", "from"}
    words = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in (rec.get("title") or "").split()]
    word = next((w for w in words if w and w not in stop), "paper")
    base = f"{surname}{rec.get('year') or 'nd'}{word}"[:40]
    key, i = base, 0
    while key in taken:
        i += 1
        key = f"{base}{chr(ord('a') + i - 1) if i <= 26 else i}"
    return key
