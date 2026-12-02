"""Write one short synthesis paragraph per theme from verified notes only.

The model never sees a paper's text or abstract here -- only the verified
claims stored in data/notes/. Output is validated: every citation key must
be one it was given, only a tiny set of LaTeX commands is allowed, and any
sentence without a citation is dropped. If validation fails the theme keeps
its previous paragraph.
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional

import config
from storage import now_iso

log = logging.getLogger(__name__)

PROMPT = """You are writing ONE section of a concise, parsimonious literature review on GAMES IN EDUCATION.

Section: "{title}" ({description})

Below are the studies assigned to this section, each with claims that were VERIFIED against the study's own full text. Write a single synthesis (one or two short paragraphs, at most {max_words} words in total) that:
- states what the evidence collectively shows, where studies agree, where they conflict, and how strong the evidence is (use the design and sample information: e.g. a single small quasi-experiment is weaker than a meta-analysis);
- uses ONLY the claims provided. Do not add facts, numbers or explanations from your own knowledge. Do not generalise beyond what the claims support;
- is parsimonious: group studies rather than listing them one by one, no filler, no repetition, no promotional language;
- cites every sentence with natbib commands \\citep{{key}} or \\citet{{key}} (several keys: \\citep{{key1,key2}}), using ONLY the keys given;
- is valid LaTeX using only \\citep, \\citet and \\textit. Do not use markdown, headings, lists or math. Write literal & % $ # _ as \\& \\% \\$ \\# \\_ .
{coverage_note}
STUDIES ({count}):
{papers_block}

Output ONLY the LaTeX text of the section body."""

_ALLOWED_CMDS = {"citep", "citet", "textit", "cite", "emph"}


def _label(n: dict) -> str:
    return f"{n['design']}; {n['sample']}; {n['education_level']}; {n['game_category']}"


def select_papers(notes: List[dict]) -> List[dict]:
    by_cited = sorted(notes, key=lambda n: (-(n.get("cited_by") or 0), -(n.get("year") or 0)))
    by_recent = sorted(notes, key=lambda n: (-(n.get("year") or 0), -(n.get("cited_by") or 0)))
    chosen, seen = [], set()
    half = config.SYNTHESIS_MAX_PAPERS * 2 // 3
    for n in by_cited[:half] + by_recent:
        if n["bibkey"] not in seen and len(chosen) < config.SYNTHESIS_MAX_PAPERS:
            seen.add(n["bibkey"])
            chosen.append(n)
    return chosen


def _papers_block(papers: List[dict]) -> str:
    blocks = []
    for n in papers:
        claims = "\n".join(f"   - {f['claim']}" for f in n["findings"][:3])
        blocks.append(f"[{n['bibkey']}] ({_label(n)})\n{claims}")
    return "\n\n".join(blocks)


def _clean(text: str, allowed_keys: set) -> Optional[str]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"```\s*$", "", text.strip())
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\\textit{\1}", text)       # markdown italics
    text = re.sub(r"(?<!\\)([&%$#_])", r"\\\1", text)                          # unescaped specials
    for cmd in re.findall(r"\\([a-zA-Z]+)", text):
        if cmd not in _ALLOWED_CMDS:
            log.warning("Synthesis used disallowed LaTeX command \\%s -- rejected.", cmd)
            return None
    for group in re.findall(r"\\cite[pt]?\{([^}]*)\}", text):
        for key in (k.strip() for k in group.split(",")):
            if key not in allowed_keys:
                log.warning("Synthesis cited unknown key %r -- rejected.", key)
                return None
    paragraphs = []
    for para in re.split(r"\n\s*\n", text):
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\\])", para.strip())
        kept = [s for s in sentences if re.search(r"\\cite[pt]?\{", s)]
        if kept:
            paragraphs.append(" ".join(kept))
    out = "\n\n".join(paragraphs)
    if not out or len(out.split()) > config.SYNTHESIS_MAX_WORDS * 1.5:
        log.warning("Synthesis empty or over length (%d words) -- rejected.", len(out.split()))
        return None
    return out


def synthesize_theme(slug: str, notes: List[dict], client) -> Optional[dict]:
    theme = next((t for t in config.THEMES if t[0] == slug), None)
    if not theme or not notes:
        return None
    papers = select_papers(notes)
    omitted = len(notes) - len(papers)
    prompt = PROMPT.format(
        title=theme[1], description=theme[2], max_words=config.SYNTHESIS_MAX_WORDS,
        coverage_note=(f"\nNote: {omitted} further studies in this section are listed in the evidence table but not given here.\n"
                       if omitted else ""),
        count=len(papers), papers_block=_papers_block(papers),
    )
    response = client.messages.create(
        model=config.MODEL, max_tokens=config.SYNTHESIS_MAX_TOKENS,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
    text = _clean(raw, {n["bibkey"] for n in papers})
    if text is None:
        return None
    return {"text": text, "n_papers": len(notes), "updated": now_iso()}
