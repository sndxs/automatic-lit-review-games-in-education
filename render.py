"""Render the review (.tex) as a pure function of the committed data.

Everything factual -- the bibliography, the evidence table, the counts --
is generated here, deterministically, from verified notes and record
states. Only the per-theme synthesis paragraphs come from a model (see
synthesizer.py), and those are stored in data/sections.json.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from typing import List

import config
from latex_utils import escape_latex, latex_safe
from storage import Store


_PARTICLES = {"de", "da", "do", "dos", "das", "del", "della", "di", "van", "von", "der", "den", "la", "le",
              "bin", "ibn", "al", "el", "ter"}


def _split_name(name: str):
    """(surname, given names); handles 'Last, First' and 'First de Last'."""
    name = name.strip()
    if "," in name:
        last, given = name.split(",", 1)
        return last.strip(), given.strip()
    parts = name.split()
    if len(parts) <= 1:
        return name, ""
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in _PARTICLES:
        i -= 1
    return " ".join(parts[i:]), " ".join(parts[:i])


def _surname(name: str) -> str:
    return _split_name(name)[0]


def _initials(name: str) -> str:
    given = _split_name(name)[1]
    return " ".join(f"{p[0].upper()}." for p in re.split(r"[\s\-]+", given) if p and p[0].isalpha())


def _short_authors(authors: List[str]) -> str:
    if not authors:
        return "Anonymous"
    if len(authors) == 1:
        return _surname(authors[0])
    if len(authors) == 2:
        return f"{_surname(authors[0])} and {_surname(authors[1])}"
    return f"{_surname(authors[0])} et al."


def _apa_authors(authors: List[str]) -> str:
    def fmt(a):
        ini = _initials(a)
        return escape_latex(f"{_surname(a)}, {ini}" if ini else _surname(a))
    if not authors:
        return "Anonymous"
    shown = [fmt(a) for a in authors[:20]]
    if len(authors) > 20:
        return ", ".join(shown) + ", \\ldots"
    if len(shown) == 1:
        return shown[0]
    return ", ".join(shown[:-1]) + ", \\& " + shown[-1]


def _ascii_sort_key(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def _bib_labels(notes: List[dict]) -> dict:
    """natbib labels like 'Smith et al.(2024a)', disambiguated when needed."""
    groups = defaultdict(list)
    for n in notes:
        groups[(_short_authors(n["authors"]), n.get("year") or "n.d.")].append(n)
    labels = {}
    for (who, year), items in groups.items():
        items.sort(key=lambda n: _ascii_sort_key(n["title"]))
        for i, n in enumerate(items):
            suffix = chr(ord("a") + i) if len(items) > 1 and i < 26 else ""
            labels[n["bibkey"]] = latex_safe(f"{who}({year}{suffix})")
    return labels


def render_bibliography(notes: List[dict]) -> str:
    labels = _bib_labels(notes)
    entries = []
    for n in sorted(notes, key=lambda n: (_ascii_sort_key(_surname(n["authors"][0]) if n["authors"] else "zzz"),
                                          n.get("year") or 0, _ascii_sort_key(n["title"]))):
        link = f"https://doi.org/{n['doi']}" if n.get("doi") else n.get("url", "")
        venue = (" \\textit{" + escape_latex(n["venue"]) + "}.") if n.get("venue") else ""
        url_part = (" \\url{" + link + "}") if link else ""
        title = escape_latex(n["title"].rstrip("."))
        body = f"{_apa_authors(n['authors'])} ({n.get('year') or 'n.d.'}). {title}.{venue}{url_part}"
        entries.append(f"\\bibitem[{labels[n['bibkey']]}]{{{n['bibkey']}}}\n{body}\n")
    return "\n".join(entries) if entries else "\\bibitem[None(0)]{placeholder} No studies included yet.\n"


def _cell(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + "\u2026"
    return escape_latex(text).replace("\u2026", "\\ldots{}")


def render_evidence_table(notes: List[dict]) -> str:
    if not notes:
        return "No studies have been read and included yet.\n"
    rows = []
    for n in sorted(notes, key=lambda n: (-(n.get("year") or 0), _ascii_sort_key(n["title"]))):
        rows.append(" & ".join([
            f"\\citet{{{n['bibkey']}}}",
            _cell(n["game_category"].replace("-", " "), 30),
            _cell(f"{n['education_level'].replace('-', ' ')}; {n['subject_domain']}", 60),
            _cell(f"{n['design'].replace('-', ' ')}; {n['sample']}", 70),
            _cell(n["key_finding"], 220),
        ]) + " \\\\")
    header = ("\\textbf{Study} & \\textbf{Game type} & \\textbf{Level; domain} & "
              "\\textbf{Design; sample} & \\textbf{Key finding (verified)} \\\\")
    return ("{\\footnotesize\n\\setlength{\\tabcolsep}{3pt}\n"
            "\\newcolumntype{R}[1]{>{\\raggedright\\arraybackslash}p{#1}}\n"
            "\\begin{longtable}{@{}R{2.3cm}R{2.0cm}R{2.5cm}R{2.9cm}R{6.1cm}@{}}\n"
            f"\\toprule\n{header}\n\\midrule\n\\endfirsthead\n"
            f"\\toprule\n{header}\n\\midrule\n\\endhead\n\\bottomrule\n\\endfoot\n"
            + "\n".join(rows) + "\n\\end{longtable}\n}\n")


def render_theme_sections(store: Store, notes: List[dict]) -> str:
    by_theme = defaultdict(list)
    for n in notes:
        by_theme[n["theme"]].append(n)
    parts = []
    for slug, title, _ in config.THEMES:
        count = len(by_theme.get(slug, []))
        sec = store.sections.get(slug)
        if count == 0:
            continue    # parsimony: themes without studies are omitted until they have some
        elif sec and sec.get("text"):
            body = sec["text"]
            if count > sec.get("n_papers", count):
                body += f"\n\n\\emph{{({count - sec['n_papers']} further study/studies have been added since this paragraph was written; see the evidence table.)}}"
        else:
            body = f"\\emph{{{count} included study/studies; synthesis pending.}}"
        parts.append(f"\\subsection{{{title}}}\n{body}\n")
    return "\n".join(parts) if parts else "\\emph{No studies have been read and included yet.}\n"


def render_method_counts(store: Store, notes: List[dict]) -> str:
    c = Counter(r["status"] for r in store.records.values())
    total = len(store.records)
    return (
        "\\textbf{Corpus status (computed from the repository data at the time of writing).} "
        f"{total} candidate records have passed the title--abstract pre-screen; "
        f"{c['included'] + c['excluded']} had a retrievable full text and were read; "
        f"of those, {c['included']} are included here and {c['excluded']} were judged out of scope after reading. "
        f"A further {c['queued']} candidates are queued to be read, and {c['no_fulltext']} could not be obtained "
        "as open-access full text (they are tracked in the repository but are not part of this review).")


def render(store: Store, mode: str) -> str:
    """mode: 'interim' (auto-generated) or 'official' (human-approved via PR merge)."""
    notes = store.all_notes()
    updated = (store.state.get("last_content_update") or "")[:10] or "no studies yet"
    n = len(notes)
    if mode == "official":
        status = ("\\textbf{Official version.} This version was approved by the author through a merged pull request. "
                  "The continuously updated, not-yet-reviewed draft is the \\emph{interim} version in the same repository.")
    else:
        status = ("\\textbf{Interim version (automatically generated).} This draft is rebuilt every day from newly read "
                  "papers and has \\textbf{not} been reviewed by a human. The reviewed \\emph{official} version is "
                  "published separately.")
    abstract = (
        f"This continuously updated review synthesises research on games in education. It currently covers "
        f"{n} stud{'y' if n == 1 else 'ies'} whose open-access {'full text was' if n == 1 else 'full texts were'} read in full, with every reported finding "
        "checked against a verbatim passage of the study. It organises the evidence by theme, notes where designs and "
        "samples limit what can be concluded, and lists each study in a compact evidence table.")
    tex = config.TEMPLATE_PATH.read_text(encoding="utf-8")
    repl = {
        "@@TITLE@@": config.REVIEW_TITLE,
        "@@DATE_LINE@@": f"Content last updated: {updated}",
        "@@STATUS_BOX@@": status,
        "@@ABSTRACT@@": abstract,
        "@@METHOD_COUNTS@@": render_method_counts(store, notes),
        "@@EVIDENCE_TABLE@@": render_evidence_table(notes),
        "@@THEME_SECTIONS@@": render_theme_sections(store, notes),
        "@@BIBLIOGRAPHY@@": render_bibliography(notes),
    }
    for k, v in repl.items():
        tex = tex.replace(k, v)
    return tex
