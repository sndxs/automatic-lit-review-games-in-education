"""Small shared helpers for safely inserting raw/LLM-produced text into LaTeX
source, used by paper_updater.py and deep_dive_news.py's report generation."""

import re

_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def latex_safe(text: str) -> str:
    """Make text compilable with pdflatex + inputenc(utf8) + T1: keep Latin-1 / Latin Extended-A and
    common punctuation, fold everything else (Greek, Cyrillic, CJK, rare symbols) to ASCII or drop it.
    Source metadata (author names, titles) can contain any script."""
    import unicodedata
    out = []
    for ch in text or "":
        o = ord(ch)
        if o < 0x180 or 0x2010 <= o <= 0x2027 or 0x2030 <= o <= 0x203A or ch == "€":
            out.append(ch)
        else:
            out.append(unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode())
    return "".join(out)


def escape_latex(text: str) -> str:
    """Escape LaTeX special characters in text that didn't come from an LLM
    already asked to produce LaTeX (e.g. a raw record title inserted
    directly by Python)."""
    return "".join(_LATEX_ESCAPES.get(ch, ch) for ch in latex_safe(text))


def markdown_to_latex_italics(text: str) -> str:
    """Defensive cleanup: a model instructed to output LaTeX occasionally
    emits *word* for italics anyway -- convert it rather than leave stray
    asterisks in the compiled document."""
    return re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\\textit{\1}", text or "")


def write_text_lf(path, text: str) -> None:
    """Write UTF-8 with LF newlines on every platform (stable diffs between Windows and CI)."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
