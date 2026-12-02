"""Prints the commit message for the daily data commit."""
import json
from datetime import datetime, timezone

try:
    s = json.load(open("out/run_summary.json", encoding="utf-8"))
    detail = f"{len(s['included'])} read and included, {len(s['no_fulltext'])} without open full text"
except Exception:
    detail = "run summary unavailable"
print(f"Daily run {datetime.now(timezone.utc):%Y-%m-%d}: {detail}")
