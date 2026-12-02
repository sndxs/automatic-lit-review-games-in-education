"""Offline end-to-end check of everything except live searching and the real model.

    python tests/smoke_offline.py

Uses a temporary data directory and a FAKE model that (a) quotes real text
from a real PDF for one finding, (b) also invents a quote that is NOT in the
paper, and (c) writes a synthesis containing an uncited sentence. The test
asserts that the invented quote and the uncited sentence are rejected, and
that the interim paper, the official paper, the approval-PR body and the
email all build.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="gie_smoke_"))
for name, rel in {
    "DATA_DIR": "data", "NOTES_DIR": "data/notes", "RECORDS_PATH": "data/records.jsonl",
    "STATE_PATH": "data/state.json", "SECTIONS_PATH": "data/sections.json",
    "CANDIDATES_CSV": "data/candidates.csv", "PAPERS_DIR": "papers", "OUT_DIR": "out",
    "BACKUPS_DIR": "backups", "INTERIM_PAPER_PATH": "interim.tex", "OFFICIAL_PAPER_PATH": "official.tex",
}.items():
    setattr(config, name, tmp / rel)
(tmp / "data" / "notes").mkdir(parents=True)
(tmp / "out").mkdir()

import fulltext  # noqa: E402
import main  # noqa: E402
import notifier  # noqa: E402
import promote  # noqa: E402
from storage import Store, new_record  # noqa: E402

pdfs = sorted((ROOT / "papers").glob("*.pdf"))
assert len(pdfs) >= 2, "put at least two PDFs in papers/ (run main.py's full-text step once) before this test"


class FakeClient:
    def __init__(self):
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, model, max_tokens, messages):
        prompt = messages[0]["content"]
        if "<paper>" in prompt:
            text = prompt.split("<paper>", 1)[1].split("</paper>", 1)[0]
            if "EXCLUDE-ME" in prompt:
                body = '{"include": false, "exclude_reason": "not about education"}'
            else:
                sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)) if 15 <= len(s.split()) <= 30]
                real = sentences[len(sentences) // 2]
                body = ('{"include": true, "exclude_reason": null, "theme": "serious-games-simulations", '
                        '"game_category": "serious-game-or-simulation", "education_level": "higher-education", '
                        '"subject_domain": "programming", "country_context": "not reported", "design": "quasi-experimental", '
                        '"sample": "N = 40", "key_finding": "Fake headline result.", '
                        '"findings": [{"claim": "A real, supported claim.", "quote": ' + __import__("json").dumps(real) + '}, '
                        '{"claim": "An invented claim.", "quote": "this sentence does not appear anywhere in the paper at all really"}], '
                        '"limitations": []}')
        else:
            key = re.search(r"^\[([a-z0-9]+)\]", prompt, re.M).group(1)
            body = f"Evidence from small studies is positive \\citep{{{key}}}. This sentence has no citation and must be dropped."
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=body)])


store, summary = Store(), main.Summary()
for i, pdf in enumerate(pdfs[:2]):
    rec = new_record(uid=f"test:{i}", source="test", title=f"Test paper {i}: games and learning for students",
                     authors=["Ada Lovelace", "Alan Turing"], year=2025, venue="Journal of Tests & Checks",
                     doi=f"10.1234/test{i}", url=f"https://doi.org/10.1234/test{i}", pdf_urls=[f"file://{pdf}"], cited_by=10 - i)
    store.add(rec)

def fake_fetch(rec, urls):
    pdf = pdfs[int(rec["uid"].split(":")[1])]
    pages = fulltext._extract_pages(pdf.read_bytes())
    if rec["uid"] == "test:1":
        pages = [p + "\nEXCLUDE-ME" for p in pages]
    return fulltext.FullText(text="\n".join(pages), pages=pages, url=f"file://{pdf}", path=str(pdf))

fulltext.fetch_fulltext = fake_fetch
client = FakeClient()
main.read_stage(store, summary, client, 5)
assert len(summary.included) == 1 and len(summary.excluded) == 1, (summary.included, summary.excluded)
assert summary.included[0]["quotes_verified"] == "1/2", summary.included[0]["quotes_verified"]
print("OK  reading: invented quote rejected, off-topic paper excluded")

main.synthesis_stage(store, summary, client)
sec = store.sections["serious-games-simulations"]["text"]
assert "no citation" not in sec and "\\citep{" in sec, sec
print("OK  synthesis: uncited sentence dropped")

main.render_stage(store, summary)
assert summary.paper_changed and config.INTERIM_PAPER_PATH.with_suffix(".pdf").exists(), summary.errors
print("OK  interim paper rendered and compiled")

assert promote.main() == 0 and config.OFFICIAL_PAPER_PATH.with_suffix(".pdf").exists()
assert "Approve" in (config.OUT_DIR / "pr_title.txt").read_text()
print("OK  official paper + approval-PR text built")

store.save()
(config.OUT_DIR / "run_summary.json").write_text(__import__("json").dumps(summary.to_json(store)), encoding="utf-8")
subject, text, html_body = notifier.build(summary.to_json(store), "https://github.com/x/y/pull/1", "https://github.com/x/y/actions/runs/1")
assert "pull/1/files" in text and "pull/1/files" in html_body
print("OK  email built:", subject)
print("Temp dir:", tmp)
