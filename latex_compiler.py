"""Compiles a .tex file to PDF.

Prefers latexmk. latexmk needs Perl, which is missing in some Windows shells
(e.g. the scheduled-task PowerShell), so if latexmk is absent or fails because
Perl is missing, fall back to running pdflatex three times (enough for natbib
citations, longtable widths and cross-references; the bibliography is an inline
thebibliography, so no BibTeX pass is needed).
"""

from __future__ import annotations

import logging
import shutil
import subprocess

log = logging.getLogger("latex_compiler")


def _run(cmd, cwd=None, timeout=300):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd, errors="replace")


def _pdflatex_passes(tex_path) -> bool:
    exe = shutil.which("pdflatex")
    if exe is None:
        log.warning("pdflatex not found on PATH -- cannot compile %s.", tex_path.name)
        return False
    for i in range(3):
        result = _run([exe, "-interaction=nonstopmode", "-halt-on-error", tex_path.name], cwd=str(tex_path.parent))
        if result.returncode != 0:
            log.error("pdflatex pass %d failed for %s:\n%s", i + 1, tex_path.name, result.stdout[-3000:])
            return False
    log.info("Compiled %s -> %s (pdflatex fallback)", tex_path.name, tex_path.with_suffix(".pdf").name)
    return True


def compile_pdf(tex_path) -> bool:
    """Compile tex_path to a PDF alongside it. Returns True on success."""
    if shutil.which("latexmk") is not None:
        try:
            result = _run(["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-cd", str(tex_path)])
        except Exception:
            log.exception("Failed to invoke latexmk for %s.", tex_path.name)
            return _pdflatex_passes(tex_path)
        if result.returncode == 0:
            log.info("Compiled %s -> %s", tex_path.name, tex_path.with_suffix(".pdf").name)
            return True
        if "perl" in (result.stdout + result.stderr).lower():
            log.info("latexmk needs Perl, which is unavailable here -- falling back to pdflatex.")
            return _pdflatex_passes(tex_path)
        log.error("latexmk failed for %s (exit %d):\n%s", tex_path.name, result.returncode, result.stdout[-3000:])
        return False
    return _pdflatex_passes(tex_path)
