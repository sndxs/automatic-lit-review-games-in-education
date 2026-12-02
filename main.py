"""Daily pipeline: discover -> read full texts -> snowball -> synthesise -> render interim paper.

Usage:
    python main.py                      # normal daily run
    python main.py --max-reads 5        # read at most 5 papers this run
    python main.py --skip-discovery     # only work through the existing queue
    python main.py --render-only        # rebuild the interim paper from stored data

Writes out/run_summary.json for notifier.py. Committing, the approval PR and
the email are done by the GitHub Actions workflow (see .github/workflows).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import List

import config
import fulltext
import latex_compiler
from latex_utils import write_text_lf as _write
import reader
import relevance
import render
import synthesizer
from sources import arxiv, eric, openalex, s2, unpaywall
from storage import Store, make_bibkey, new_record, now_iso

log = logging.getLogger("main")


def setup_logging() -> None:
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(config.LOGS_DIR / f"{datetime.now():%Y-%m-%d}.log", encoding="utf-8"),
                logging.StreamHandler(sys.stdout)]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


class Summary:
    def __init__(self) -> None:
        self.started = now_iso()
        self.new_candidates = 0
        self.already_seen = 0
        self.filtered = 0
        self.included: List[dict] = []
        self.excluded: List[dict] = []
        self.no_fulltext: List[dict] = []
        self.errors: List[str] = []
        self.paper_changed = False
        self.pdf_compiled = False
        self.reading_skipped_reason = ""
        self.touched_themes: set = set()

    def to_json(self, store: Store) -> dict:
        counts = {s: len(store.by_status(s)) for s in ("queued", "no_fulltext", "included", "excluded")}
        return {
            "date": datetime.now().strftime("%Y-%m-%d"), "started": self.started, "finished": now_iso(),
            "new_candidates": self.new_candidates, "already_seen": self.already_seen,
            "filtered_off_topic": self.filtered, "included": self.included, "excluded": self.excluded,
            "no_fulltext": self.no_fulltext, "errors": self.errors, "paper_changed": self.paper_changed,
            "pdf_compiled": self.pdf_compiled, "reading_skipped_reason": self.reading_skipped_reason,
            "corpus": counts,
        }


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def ingest(store: Store, candidates: List[dict], summary: Summary) -> None:
    for c in candidates:
        abstract = c.pop("abstract", "")
        if not c.get("title") or not relevance.is_relevant(c["title"], abstract):
            summary.filtered += 1
            continue
        existing = store.find_existing(c)
        if existing:
            summary.already_seen += 1
            if store.merge_urls(existing, c) and existing["status"] == "no_fulltext" \
                    and any(u not in existing["tried_urls"] for u in existing["pdf_urls"]):
                existing["status"] = "queued"
            continue
        rec = new_record(**c)
        if not rec["pdf_urls"]:
            rec["status"], rec["reason"] = "no_fulltext", "no open-access link in the record"
        store.add(rec)
        summary.new_candidates += 1


def discover(store: Store, summary: Summary) -> None:
    sources = []
    if config.ENABLE_OPENALEX:
        sources.append(openalex)
    if config.ENABLE_ERIC:
        sources.append(eric)
    if config.ENABLE_ARXIV:
        sources.append(arxiv)
    dead = set()
    for facet in config.FACETS:
        for src in sources:
            if src.NAME in dead:
                continue
            key = f"{src.NAME}:{facet['key']}"
            page_done = store.state["backfill_pages"].get(key, 0)
            jobs = [("recent", 1)]
            if page_done < config.BACKFILL_MAX_PAGE and len(store.by_status("queued")) < config.QUEUE_SOFT_LIMIT:
                jobs.append(("backfill", page_done + 1))
            for mode, page in jobs:
                try:
                    cands = src.fetch(facet, mode, page)
                except src.SourceError as exc:
                    log.warning("%s [%s/%s]: %s", src.NAME, facet["key"], mode, exc)
                    summary.errors.append(f"{src.NAME} {facet['key']} {mode}: {exc}")
                    dead.add(src.NAME)   # one failure (e.g. exhausted budget) is enough to skip the rest today
                    break
                log.info("%s [%s/%s p%d]: %d raw", src.NAME, facet["key"], mode, page, len(cands))
                if mode == "backfill":
                    store.state["backfill_pages"][key] = page
                ingest(store, cands, summary)
        store.save()


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def _parse_date(s: str):
    try:
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def resolve_missing_links(store: Store) -> None:
    """Cheap retry: look for new OA links (Unpaywall, Semantic Scholar) for records without a usable full text."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=config.RETRY_AFTER_DAYS)
    eligible = []
    for r in store.by_status("no_fulltext"):
        if r["tries"] >= config.MAX_FULLTEXT_TRIES or not r.get("doi"):
            continue
        last = _parse_date(r.get("last_tried", ""))
        if last is None or last < cutoff:
            eligible.append(r)
    eligible.sort(key=lambda r: -r.get("cited_by", 0))
    for r in eligible[:config.RETRY_PER_RUN]:
        urls = unpaywall.pdf_urls_for_doi(r["doi"]) + s2.open_access_pdf_for_doi(r["doi"])
        for u in urls:
            if u not in r["pdf_urls"]:
                r["pdf_urls"].append(u)
        r["tries"] += 1
        r["last_tried"] = now_iso()
        if any(u not in r["tried_urls"] for u in r["pdf_urls"]):
            r["status"] = "queued"
        time.sleep(0.5)


def pick_batch(store: Store, n: int) -> List[dict]:
    queued = store.by_status("queued")
    by_recent = sorted(queued, key=lambda r: r.get("date") or "", reverse=True)
    by_cited = sorted(queued, key=lambda r: (-(r.get("cited_by") or 0), r.get("date") or ""), reverse=False)
    chosen: List[dict] = by_recent[:max(1, int(n * config.RECENT_SHARE_OF_READS))] if n else []
    for r in by_cited:
        if len(chosen) >= n:
            break
        if r not in chosen:
            chosen.append(r)
    return chosen[:n]


def read_stage(store: Store, summary: Summary, client, max_reads: int) -> None:
    if client is None:
        summary.reading_skipped_reason = "ANTHROPIC_API_KEY is not set, so no papers could be read this run."
        log.warning(summary.reading_skipped_reason)
        return
    resolve_missing_links(store)
    batch = pick_batch(store, max_reads)
    log.info("Reading up to %d paper(s) (%d queued in total).", len(batch), len(store.by_status("queued")))
    for rec in batch:
        label = f"{rec['title'][:80]!r} ({rec['uid']})"
        urls = [u for u in rec["pdf_urls"] if u not in rec["tried_urls"]]
        try:
            ft = fulltext.fetch_fulltext(rec, urls)
        except fulltext.FullTextError as exc:
            rec["tried_urls"] = sorted(set(rec["tried_urls"]) | set(urls))
            rec["tries"] += 1
            rec["last_tried"] = now_iso()
            rec["status"], rec["reason"] = "no_fulltext", str(exc)
            summary.no_fulltext.append({"title": rec["title"], "reason": str(exc), "url": rec["url"]})
            log.info("No full text for %s: %s", label, exc)
            store.save()
            continue

        try:
            result = reader.read_paper(rec, ft, client)
        except Exception as exc:
            log.exception("Reading failed for %s", label)
            rec["read_errors"] = rec.get("read_errors", 0) + 1
            summary.errors.append(f"reading {rec['uid']}: {exc}")
            if rec["read_errors"] >= 3:
                rec["status"], rec["reason"] = "no_fulltext", "reading failed repeatedly"
            store.save()
            continue

        rec["read_at"] = now_iso()
        if result.include:
            rec["bibkey"] = make_bibkey(rec, store.taken_bibkeys())
            result.notes["bibkey"] = rec["bibkey"]
            store.save_notes(rec["bibkey"], result.notes)
            rec["status"], rec["reason"] = "included", ""
            store.state["last_content_update"] = now_iso()
            summary.touched_themes.add(result.notes["theme"])
            summary.included.append({
                "title": rec["title"], "authors": rec["authors"][:3], "year": rec.get("year"),
                "key_finding": result.notes["key_finding"], "url": rec["url"], "theme": result.notes["theme"],
                "quotes_verified": result.notes["quotes_verified"]})
            log.info("INCLUDED %s -> %s (%s quotes verified)", label, rec["bibkey"], result.notes["quotes_verified"])
        else:
            rec["status"], rec["reason"] = "excluded", result.reason
            summary.excluded.append({"title": rec["title"], "reason": result.reason, "url": rec["url"]})
            log.info("excluded %s: %s", label, result.reason)
        store.save()


def snowball_stage(store: Store, summary: Summary) -> None:
    seeds = summary.included
    if not seeds:
        return
    by_title = {r["title"]: r for r in store.by_status("included")}
    done = 0
    for s in seeds:
        rec = by_title.get(s["title"])
        if not rec or not rec.get("doi") or done >= config.SNOWBALL_MAX_SEEDS:
            continue
        done += 1
        cands = s2.snowball(rec["doi"], config.SNOWBALL_MAX_PER_RELATION)
        log.info("Snowball from %s: %d raw candidates", rec["bibkey"], len(cands))
        ingest(store, cands, summary)
        time.sleep(1)
    store.save()


# ---------------------------------------------------------------------------
# Synthesis + render
# ---------------------------------------------------------------------------

def synthesis_stage(store: Store, summary: Summary, client) -> None:
    if client is None:
        return
    notes = store.all_notes()
    by_theme: dict = {}
    for n in notes:
        by_theme.setdefault(n["theme"], []).append(n)
    todo = set(summary.touched_themes) | {t for t in by_theme if not (store.sections.get(t) or {}).get("text")}
    for slug in config.THEME_SLUGS:
        if slug not in todo or slug not in by_theme:
            continue
        try:
            sec = synthesizer.synthesize_theme(slug, by_theme[slug], client)
        except Exception as exc:
            log.exception("Synthesis failed for %s", slug)
            summary.errors.append(f"synthesis {slug}: {exc}")
            continue
        if sec is None:
            summary.errors.append(f"synthesis {slug}: model output failed validation; kept previous paragraph")
            continue
        store.sections[slug] = sec
        log.info("Synthesised theme %s from %d paper(s).", slug, len(by_theme[slug]))
    store.save()


def render_stage(store: Store, summary: Summary, compile_pdf: bool = True) -> None:
    tex = render.render(store, "interim")
    old = config.INTERIM_PAPER_PATH.read_text(encoding="utf-8") if config.INTERIM_PAPER_PATH.exists() else None
    pdf_path = config.INTERIM_PAPER_PATH.with_suffix(".pdf")
    if tex != old:
        if old is not None:
            config.BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
            (config.BACKUPS_DIR / f"interim.{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.tex").write_text(old, encoding="utf-8")
        _write(config.INTERIM_PAPER_PATH, tex)
        summary.paper_changed = True
    if compile_pdf and (summary.paper_changed or not pdf_path.exists()):
        summary.pdf_compiled = latex_compiler.compile_pdf(config.INTERIM_PAPER_PATH)
        if not summary.pdf_compiled:
            summary.errors.append("PDF compilation of the interim paper failed or latexmk is unavailable "
                                  "(the .tex was still updated).")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-reads", type=int, default=None)
    ap.add_argument("--skip-discovery", action="store_true")
    ap.add_argument("--skip-snowball", action="store_true")
    ap.add_argument("--render-only", action="store_true")
    ap.add_argument("--no-compile", action="store_true")
    args = ap.parse_args()

    setup_logging()
    for d in (config.DATA_DIR, config.NOTES_DIR, config.OUT_DIR):
        d.mkdir(parents=True, exist_ok=True)
    store, summary = Store(), Summary()
    max_reads = args.max_reads if args.max_reads is not None else config.MAX_READS_PER_RUN
    client = reader.make_client()

    stages = []
    if not args.render_only:
        if not args.skip_discovery:
            stages.append(("discovery", lambda: discover(store, summary)))
        stages.append(("reading", lambda: read_stage(store, summary, client, max_reads)))
        if config.ENABLE_SNOWBALL and not args.skip_snowball:
            stages.append(("snowball", lambda: snowball_stage(store, summary)))
        stages.append(("synthesis", lambda: synthesis_stage(store, summary, client)))
    stages.append(("render", lambda: render_stage(store, summary, not args.no_compile)))

    for name, fn in stages:
        try:
            fn()
        except Exception as exc:
            log.exception("Stage %s crashed; continuing with what exists.", name)
            summary.errors.append(f"stage {name} crashed: {exc}")

    store.state["last_run"] = now_iso()
    store.save()
    store.export_csv()
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    (config.OUT_DIR / "run_summary.json").write_text(
        json.dumps(summary.to_json(store), indent=1, ensure_ascii=False), encoding="utf-8")
    log.info("Done: %d new candidates, %d included, %d excluded, %d without full text, %d error(s).",
             summary.new_candidates, len(summary.included), len(summary.excluded),
             len(summary.no_fulltext), len(summary.errors))


if __name__ == "__main__":
    main()
