# Games in Education: continuous literature review

A literature review of **games in education** that updates itself every day and only ever says
what it has actually read.

- **Interim paper** (`literature_review_interim.pdf`): rebuilt automatically every day from newly read papers. Not human-reviewed.
- **Official paper** (`literature_review_official.pdf`): changes only when you merge the approval pull request.
- **Daily email**: what was read, what could not be read, the interim PDF attached, and a link to the approval PR.

## The evidence rule

A paper is cited only if its **open-access full text was downloaded and read in full**. Each finding recorded
for a paper must come with a verbatim quote, and Python checks that quote against the extracted PDF text
(and records the page). Findings whose quote is not found are discarded; a paper with no verifiable finding
is not included. The synthesis step sees only these verified claims, never abstracts, and its output is
rejected if it cites an unknown paper or contains an uncited sentence. Papers found without an obtainable
full text are tracked in `data/candidates.csv` and the daily email, but never appear in the review body.

## Daily flow (GitHub Actions, `.github/workflows/daily.yml`)

1. **Discover** (`main.py`): OpenAlex, ERIC and arXiv, in nine facets (game-based learning, gamification, serious games,
   video-game effects, commercial games repurposed, tabletop/role-play/escape rooms, game-based assessment, game design as
   learning, esports/play). Each day pulls the newest results plus one deeper "backfill" page per facet. A cheap
   title/abstract pre-screen drops obvious noise. Semantic Scholar snowballs from newly included papers.
2. **Read**: up to `MAX_READS_PER_RUN` (default 20) queued papers per day, 40% newest and 60% most cited. Each is downloaded
   (open-access links only; Unpaywall and Semantic Scholar are used to find links), text-extracted, and read by Claude.
   Out-of-scope papers are recorded as `excluded` with a reason.
3. **Synthesise**: for each theme that gained papers, one short paragraph written from verified claims only.
4. **Render**: `literature_review_interim.tex/.pdf` is a pure function of `data/`. The bibliography, evidence table and
   counts are generated in Python; only the theme paragraphs come from the model.
5. **Commit** `data/` and the interim paper to `main`.
6. **Approval PR** (`scripts/prepare_pr.sh`): keeps one open pull request, branch `promote/interim`, that proposes the
   current content as the official paper. **Merging it is your approval.**
7. **Email** (`notifier.py`) with a link to the PR's *Files changed* tab.

## Approving the official paper

Open the link in the daily email (github.com or the GitHub mobile app), read the changes or the interim PDF, and press
**Merge pull request**. You can also ignore the PR for as long as you like; it keeps updating until merged, and the next
daily run opens a new one after a merge. The previous official version is always in git history.

## Setup (once)

Repository **Settings > Secrets and variables > Actions > New repository secret**:

| Secret | Needed? | What for |
|---|---|---|
| `ANTHROPIC_API_KEY` | yes | reading papers and writing syntheses |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | yes (for email) | Gmail SMTP; create an App Password at https://myaccount.google.com/apppasswords |
| `NOTIFY_EMAIL_TO` | optional | recipient; defaults to `GMAIL_ADDRESS` |
| `OPENALEX_API_KEY` | strongly recommended | free key at https://openalex.org/settings/api; without it OpenAlex shares a tiny daily budget per IP, which GitHub's runners exhaust |
| `S2_API_KEY` | optional | free; avoids rate limits when snowballing |
| `CONTACT_EMAIL` | optional | enables Unpaywall lookups (finds more open full texts) and OpenAlex's polite pool; only sent to those services if set |

Repository **Settings > Actions > General > Workflow permissions**: *Read and write permissions* and tick
*Allow GitHub Actions to create and approve pull requests* (needed for the approval PR).

Cost and speed: every read paper is one model call over its full text (up to about 110k characters), plus one short call per
changed theme. Daily cost therefore scales with `MAX_READS_PER_RUN`. To drain the backlog faster, use **Actions > Daily
literature review > Run workflow** and set a larger `max_reads`.

## Running locally

```powershell
pip install -r requirements.txt
copy .env.example .env      # fill in keys
python main.py --max-reads 3
python notifier.py          # writes out/email_preview.html if Gmail is not configured
python promote.py           # builds the official paper locally (the workflow does this on a branch)
python tests/smoke_offline.py   # offline end-to-end test with a fake model
```
Needs LaTeX (`latexmk`) on PATH to build PDFs (MiKTeX or TeX Live).

## Where things live

| Path | Content |
|---|---|
| `data/records.jsonl` | every candidate and its status: queued, no_fulltext, included, excluded |
| `data/notes/*.json` | verified notes per included paper (claims, quotes, page numbers) |
| `data/sections.json` | the model-written theme paragraphs |
| `data/candidates.csv` | spreadsheet view of all records |
| `papers/` | downloaded PDFs (local only, gitignored, never committed) |
| `config.py` | facets, pre-screen terms, themes, caps, model |

Known limits: open-access bias, English only, no formal quality appraisal, model-assisted reading (see the paper's
"Limitations" section).
