"""Central configuration for the Games in Education continuous literature review.

Evidence rule (the core design decision): a paper is only ever cited in the
review if its open-access full text was downloaded, text-extracted and read
by the model, and every finding recorded for it is backed by a verbatim
quote that was checked against the extracted text. Papers found without an
obtainable full text are tracked (data/records.jsonl, the daily email) but
never appear in the review body.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # local runs: pulls ANTHROPIC_API_KEY etc. from a gitignored .env

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"                 # committed: the review's durable memory
NOTES_DIR = DATA_DIR / "notes"           # one verified-notes JSON per included paper
RECORDS_PATH = DATA_DIR / "records.jsonl"
STATE_PATH = DATA_DIR / "state.json"
SECTIONS_PATH = DATA_DIR / "sections.json"
CANDIDATES_CSV = DATA_DIR / "candidates.csv"

PAPERS_DIR = ROOT / "papers"             # gitignored: downloaded PDFs (never committed)
LOGS_DIR = ROOT / "logs"                 # gitignored
OUT_DIR = ROOT / "out"                   # gitignored: run summary, email preview, PR body
BACKUPS_DIR = ROOT / "backups"           # gitignored

TEMPLATE_PATH = ROOT / "templates" / "review_template.tex"
INTERIM_PAPER_PATH = ROOT / "literature_review_interim.tex"    # auto-updated daily
OFFICIAL_PAPER_PATH = ROOT / "literature_review_official.tex"  # changes only via a merged PR

REVIEW_TITLE = "Games in Education: A Continuously Updated Literature Review"

# ---------------------------------------------------------------------------
# Secrets / contact (all optional; read from the environment)
# ---------------------------------------------------------------------------

# Contact email for polite-pool / Unpaywall requests. Deliberately NOT hard
# coded: it is only sent to external services if you set CONTACT_EMAIL.
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "")
OPENALEX_API_KEY = os.environ.get("OPENALEX_API_KEY", "")   # free, 10x the daily budget
S2_API_KEY = os.environ.get("S2_API_KEY", "")               # free, avoids 429s when snowballing
USER_AGENT = "games-in-education-lit-review/1.0 (research script)"

# ---------------------------------------------------------------------------
# What counts as "games in education"
# ---------------------------------------------------------------------------

# Each facet becomes one query per source. `terms` are OR-ed; when
# `edu_required` is true the query is also ANDed with EDU_QUERY_TERMS (for
# terms such as "video games" that are mostly not about education).
FACETS = [
    {"key": "game-based-learning", "edu_required": False, "terms": [
        '"game-based learning"', '"digital game-based learning"', '"educational game"',
        '"educational games"', '"learning game"', '"learning games"',
        '"games in the classroom"', '"game-based instruction"', '"game-based pedagogy"',
        '"game-based approach"', 'edutainment']},
    {"key": "gamification", "edu_required": False, "terms": [
        'gamification', 'gamified', '"gamified learning"', 'gameful', '"game elements"',
        '"game mechanics"', 'ludification']},
    {"key": "serious-games", "edu_required": False, "terms": [
        '"serious game"', '"serious games"', '"educational simulation"',
        '"simulation game"', '"simulation games"', '"game-based simulation"',
        '"immersive learning"']},
    {"key": "video-games-effects", "edu_required": True, "terms": [
        '"video game"', '"video games"', 'videogame', 'videogames', '"computer games"',
        '"digital games"', '"mobile games"', '"mobile game"']},
    {"key": "commercial-games-repurposed", "edu_required": True, "terms": [
        'Minecraft', 'Roblox', 'Fortnite', '"commercial off-the-shelf"', '"off-the-shelf games"',
        '"commercial video games"', '"commercial games"', '"Kerbal Space Program"',
        '"Civilization"', '"Among Us"', '"Animal Crossing"']},
    {"key": "tabletop-roleplay-escape", "edu_required": True, "terms": [
        '"board game"', '"board games"', '"card game"', '"card games"', 'tabletop',
        '"role-playing game"', '"roleplaying game"', '"role-playing games"',
        '"Dungeons & Dragons"', '"Dungeons and Dragons"', '"escape room"',
        '"escape rooms"', '"game jam"', '"live-action role-playing"']},
    {"key": "game-based-assessment", "edu_required": False, "terms": [
        '"game-based assessment"', '"game-based assessments"', '"stealth assessment"',
        '"gamified assessment"', '"game-based testing"', '"assessment games"',
        '"game-based evaluation"', '"gamified quiz"']},
    {"key": "game-design-learning", "edu_required": True, "terms": [
        '"game design"', '"game development"', '"game making"', '"game creation"',
        '"students design games"', '"game-design-based learning"']},
    {"key": "esports-and-play", "edu_required": True, "terms": [
        'esports', 'e-sports', '"playful learning"', '"digital play"', '"game-based classroom"']},
]

EDU_QUERY_TERMS = [
    "education", "educational", "classroom", "learning", "teaching", "students",
    "school", "curriculum", "pedagogy", "university", "teacher",
]

# Cheap local pre-screen applied to title + abstract of every candidate from
# every source: it must mention a game term AND an education term (substring
# match, accent/case-insensitive). The real relevance decision is made later
# by the model reading the full text; this only keeps obvious noise out of
# the download queue. "game theory" is blanked out before matching.
GAME_TERMS = [
    "game", "gamif", "gameful", "esport", "e-sport", "minecraft", "roblox",
    "fortnite", "escape room", "role-play", "roleplay", "role play", "dungeons",
    "tabletop", "ludic", "ludif", "edutainment", "serious play",
]
EDU_TERMS = [
    "educat", "student", "classroom", "teach", "school", "curricul", "pedagog", "instruct",
    "universit", "learner", "pupil", "kindergarten", "tutor", "learning outcome",
    "learning environment", "learning activit", "learning experience", "learning performance",
    "learning motivation", "learning achievement", "learning process", "game-based learning",
    "gamified learning", "learning game", "e-learning", "language learning", "literacy",
]
GAME_TERMS_NEGATIVE_PHRASES = ["game theor", "game-theor", "game fish", "big game", "wild game"]

# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

ENABLE_OPENALEX = True      # peer-reviewed + preprint metadata with OA PDF links (key recommended)
ENABLE_ERIC = True          # US Dept. of Education index; free, no key; many full-text PDFs
ENABLE_ARXIV = True         # free, no key; small but cheap
ENABLE_SNOWBALL = True      # Semantic Scholar refs/citations/recommendations of newly included papers

RESULTS_PER_PAGE = 50
RECENT_WINDOW_DAYS = 180    # "recent" pulls only look this far back
BACKFILL_PAGES_PER_RUN = 1  # extra deep page per facet per run, until BACKFILL_MAX_PAGE
BACKFILL_MAX_PAGE = 40      # 40 pages x 50 = up to 2000 candidates per facet per source
QUEUE_SOFT_LIMIT = 400      # stop backfilling while this many papers already wait to be read

SNOWBALL_MAX_SEEDS = 10
SNOWBALL_MAX_PER_RELATION = 10

# ---------------------------------------------------------------------------
# Full text
# ---------------------------------------------------------------------------

REQUEST_TIMEOUT_SECONDS = 40
MAX_DOWNLOAD_MB = 40
MIN_FULLTEXT_CHARS = 6000          # shorter than this = scan/stub/abstract page, not a paper
MAX_FULLTEXT_CHARS_TO_MODEL = 110_000
MAX_FULLTEXT_TRIES = 4             # attempts to obtain an OA full text before giving up
RETRY_AFTER_DAYS = 14
RETRY_PER_RUN = 25

# ---------------------------------------------------------------------------
# Reading + synthesis (Claude API)
# ---------------------------------------------------------------------------

MODEL = os.environ.get("REVIEW_MODEL", "claude-sonnet-5-5")
MAX_READS_PER_RUN = int(os.environ.get("MAX_READS_PER_RUN", "20"))   # cost control; backlog drains over days
RECENT_SHARE_OF_READS = 0.4        # this share of each day's reads goes to the newest papers
READ_MAX_TOKENS = 3500
SYNTHESIS_MAX_TOKENS = 1800
SYNTHESIS_MAX_WORDS = 260
SYNTHESIS_MAX_PAPERS = 60          # per theme, most cited + most recent
QUOTE_MAX_WORDS = 40

THEMES = [
    ("learning-outcomes", "Learning Outcomes and Achievement",
     "effects of games/gamification on knowledge, skills or achievement"),
    ("motivation-engagement", "Motivation, Engagement, and Affect",
     "motivation, engagement, enjoyment, anxiety, attitudes"),
    ("gamification", "Gamification of Instruction",
     "game elements (points, badges, leaderboards) added to non-game instruction"),
    ("serious-games-simulations", "Serious Games and Simulations",
     "purpose-built training/educational games and simulations"),
    ("commercial-games", "Commercial and Entertainment Games Repurposed for Learning",
     "off-the-shelf games (e.g. Minecraft) used for teaching"),
    ("tabletop-roleplay-escape", "Tabletop, Role-Playing, and Escape-Room Games",
     "non-digital or hybrid classroom games"),
    ("game-based-assessment", "Game-Based Assessment",
     "games used to measure learning, skills or competencies"),
    ("teachers-classroom", "Teacher Practices and Classroom Integration",
     "teacher beliefs, orchestration, implementation, school-level adoption"),
    ("equity-design", "Equity, Access, and Design Considerations",
     "gender, culture, accessibility, inclusive design, ethics of game-based education"),
    ("video-game-effects", "Educational and Cognitive Effects of Video Games",
     "cognitive, academic or socio-emotional effects of (commercial) video game play"),
    ("reviews", "Reviews and Meta-Analyses",
     "systematic reviews, meta-analyses and scoping reviews of the field"),
]
THEME_SLUGS = [t[0] for t in THEMES]

GAME_CATEGORIES = [
    "digital-educational-game", "serious-game-or-simulation", "gamification",
    "commercial-game-repurposed", "tabletop-or-roleplay", "escape-room",
    "game-based-assessment", "game-design-activity", "video-game-play-effects",
    "mixed-or-review", "other",
]
EDUCATION_LEVELS = [
    "early-childhood", "primary", "secondary", "higher-education",
    "adult-or-professional", "mixed", "not-specified",
]
DESIGNS = [
    "experimental-or-RCT", "quasi-experimental", "qualitative", "survey-or-correlational",
    "mixed-methods", "systematic-review-or-meta-analysis", "narrative-review",
    "design-and-development", "conceptual-or-theoretical", "other",
]

# ---------------------------------------------------------------------------
# Email (Gmail SMTP + app password; all from environment / GitHub secrets)
# ---------------------------------------------------------------------------

GMAIL_ADDRESS = os.environ.get("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")
NOTIFY_EMAIL_TO = os.environ.get("NOTIFY_EMAIL_TO", "") or GMAIL_ADDRESS
