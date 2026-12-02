"""Build the OFFICIAL paper from the current data (the human-approved version).

    python promote.py --prepare   # used by the workflow: writes official .tex/.pdf in the working
                                  # tree + out/pr_body.md; exit code 10 = nothing new to approve
    python promote.py             # local fallback: same, but you commit/push yourself

On GitHub the approval is a pull request that contains these official files;
merging the PR is the human "ok". The official paper is a deterministic
re-render of the stored data (same content as the interim paper, different
status box), so approving it approves exactly what the PR diff shows.
"""

from __future__ import annotations

import difflib
import re
import sys

import config
import latex_compiler
from latex_utils import write_text_lf as _write
import render
from storage import Store

EXIT_NOTHING_TO_PROMOTE = 10


def _bib_keys(tex: str) -> set:
    return set(re.findall(r"\\bibitem\[[^\]]*\]\{([^}]+)\}", tex))


def main() -> int:
    store = Store()
    new_tex = render.render(store, "official")
    old_tex = config.OFFICIAL_PAPER_PATH.read_text(encoding="utf-8") if config.OFFICIAL_PAPER_PATH.exists() else ""
    if new_tex == old_tex or (not old_tex and not store.all_notes()):
        print("Nothing to approve (official paper is up to date, or no studies have been read yet).")
        return EXIT_NOTHING_TO_PROMOTE

    _write(config.OFFICIAL_PAPER_PATH, new_tex)
    ok = latex_compiler.compile_pdf(config.OFFICIAL_PAPER_PATH)

    old_keys, new_keys = _bib_keys(old_tex), _bib_keys(new_tex)
    notes = {n["bibkey"]: n for n in store.all_notes()}
    added = sorted(new_keys - old_keys)
    body = [
        f"## Approve the updated official paper ({len(added)} new stud{'y' if len(added) == 1 else 'ies'})",
        "",
        "Merging this pull request makes the interim paper the **official** version. "
        "Read the diff of `literature_review_official.tex` (Files changed) or the interim PDF, then merge.",
        "",
    ]
    if added:
        body.append("### Studies added since the last official version")
        for k in added:
            n = notes.get(k)
            if n:
                body.append(f"- **{n['title']}** ({n.get('year')}) - {n['key_finding']}  \n  `{n['theme']}` | {n['design']} | {n['sample']} | quotes verified {n['quotes_verified']}")
    removed = sorted(old_keys - new_keys)
    if removed:
        body += ["", f"### Removed since the last official version: {', '.join(removed)}"]
    if not ok:
        body += ["", "> Note: the official PDF could not be compiled in this run; the `.tex` is the reviewable artefact."]
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    (config.OUT_DIR / "pr_body.md").write_text("\n".join(body) + "\n", encoding="utf-8")
    (config.OUT_DIR / "pr_title.txt").write_text(
        f"Approve official update: {len(added)} new stud{'y' if len(added) == 1 else 'ies'}\n", encoding="utf-8")

    diff = difflib.unified_diff(old_tex.splitlines(), new_tex.splitlines(), "official (current)", "official (proposed)", lineterm="")
    print("\n".join(list(diff)[:200]))
    print(f"\nWrote {config.OFFICIAL_PAPER_PATH.name}; PR body in out/pr_body.md")
    return 0


if __name__ == "__main__":
    sys.exit(main() if "--prepare" in sys.argv or len(sys.argv) == 1 else 2)
