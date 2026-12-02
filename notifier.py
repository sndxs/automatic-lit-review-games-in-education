"""Daily email: what was read today, what is waiting for approval, and links.

Run by the GitHub Actions workflow after the pipeline and the approval-PR
step (it reads out/run_summary.json plus PR_URL / RUN_URL from the
environment). Without Gmail credentials it writes out/email_preview.* instead
of sending, so it can be tried locally.

    python notifier.py            # normal
    python notifier.py --failure  # crash alert (pipeline step itself failed)
"""

from __future__ import annotations

import html
import json
import logging
import os
import smtplib
import sys
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config

log = logging.getLogger("notifier")
MAX_LIST = 25


def _repo_urls() -> dict:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not repo:
        return {}
    owner, name = repo.split("/", 1)
    return {
        "repo": f"https://github.com/{repo}",
        "interim_pdf": f"https://{owner}.github.io/{name}/literature_review_interim.pdf",
        "official_pdf": f"https://{owner}.github.io/{name}/literature_review_official.pdf",
    }


def build(summary: dict, pr_url: str, run_url: str):
    urls = _repo_urls()
    inc, exc, nof = summary["included"], summary["excluded"], summary["no_fulltext"]
    corpus = summary["corpus"]
    if summary.get("reading_skipped_reason"):
        headline = "No papers were read today (" + summary["reading_skipped_reason"] + ")"
    elif inc:
        headline = f"{len(inc)} new stud{'y' if len(inc) == 1 else 'ies'} read and added to the interim review"
    else:
        headline = "No new studies were added today"
    subject = f"Games in Education review: {headline.split(' (')[0]}"
    if summary["errors"]:
        subject = f"[{len(summary['errors'])} error(s)] " + subject
    if pr_url:
        subject += " | official update awaiting your approval"

    lines = [headline, ""]
    if pr_url:
        lines += ["TO APPROVE the official version: open the pull request, read the changes, press 'Merge pull request':",
                  f"  {pr_url}/files", ""]
    lines += [
        f"Corpus: {corpus['included']} included | {corpus['excluded']} read but out of scope | "
        f"{corpus['queued']} queued to read | {corpus['no_fulltext']} without open full text",
        f"Today: {summary['new_candidates']} new candidates found, {summary['already_seen']} already known, "
        f"{summary['filtered_off_topic']} filtered as off-topic by the title/abstract pre-screen",
        "",
    ]
    if inc:
        lines.append(f"ADDED TODAY ({len(inc)}) -- full text read, every finding quote-verified:")
        for p in inc[:MAX_LIST]:
            who = ", ".join(p["authors"]) or "unknown"
            lines += [f"- {p['title']} ({who}, {p['year']}) [{p['theme']}]", f"    {p['key_finding']}", f"    {p['url']}"]
        lines.append("")
    if exc:
        lines.append(f"READ BUT EXCLUDED AS OUT OF SCOPE ({len(exc)}):")
        lines += [f"- {p['title']}: {p['reason']}" for p in exc[:MAX_LIST]]
        lines.append("")
    if nof:
        lines.append(f"FOUND BUT NO OPEN FULL TEXT -- not read, not in the review ({len(nof)}):")
        lines += [f"- {p['title']} ({p['reason']})\n    {p['url']}" for p in nof[:MAX_LIST]]
        lines.append("")
    if summary["errors"]:
        lines.append("ERRORS (the rest of the run still completed where possible):")
        lines += [f"- {e}" for e in summary["errors"]]
        lines.append("")
    lines.append("LINKS")
    if urls:
        lines += [f"- Interim paper (PDF, auto-updated): {urls['interim_pdf']}",
                  f"- Official paper (PDF, last approved): {urls['official_pdf']}", f"- Repository: {urls['repo']}"]
    if run_url:
        lines.append(f"- Run log: {run_url}")
    if summary["paper_changed"]:
        lines.append("The updated interim PDF is attached.")
    text = "\n".join(lines)

    esc = html.escape
    parts = [f"<h2 style='margin:0 0 8px'>{esc(headline)}</h2>"]
    if pr_url:
        parts.append(
            f"<p style='background:#eef6ff;border:1px solid #9cc4f0;padding:10px 14px;border-radius:6px'>"
            f"<b>Official update awaiting your approval.</b> Read the changes, then press <i>Merge pull request</i>.<br>"
            f"<a href='{esc(pr_url)}/files' style='font-weight:bold'>Review and merge the pull request &rarr;</a></p>")
    parts.append(f"<p>Corpus: <b>{corpus['included']}</b> included &middot; {corpus['excluded']} read but out of scope &middot; "
                 f"{corpus['queued']} queued &middot; {corpus['no_fulltext']} without open full text.<br>"
                 f"Today: {summary['new_candidates']} new candidates, {summary['already_seen']} already known, "
                 f"{summary['filtered_off_topic']} filtered off-topic.</p>")
    if inc:
        parts.append(f"<h3>Added today ({len(inc)})</h3><ul>")
        for p in inc[:MAX_LIST]:
            parts.append(f"<li><a href='{esc(p['url'])}'>{esc(p['title'])}</a> "
                         f"({esc(', '.join(p['authors']) or 'unknown')}, {p['year']}) "
                         f"<small>[{esc(p['theme'])}]</small><br><span style='color:#444'>{esc(p['key_finding'])}</span></li>")
        parts.append("</ul>")
    if exc:
        parts.append(f"<h3>Read but out of scope ({len(exc)})</h3><ul>" + "".join(
            f"<li>{esc(p['title'])} &mdash; {esc(p['reason'])}</li>" for p in exc[:MAX_LIST]) + "</ul>")
    if nof:
        parts.append(f"<h3>Found, no open full text &mdash; not read ({len(nof)})</h3><ul>" + "".join(
            f"<li><a href='{esc(p['url'])}'>{esc(p['title'])}</a> <small>({esc(p['reason'])})</small></li>" for p in nof[:MAX_LIST]) + "</ul>")
    if summary["errors"]:
        parts.append("<h3 style='color:#b00'>Errors</h3><ul>" + "".join(f"<li>{esc(e)}</li>" for e in summary["errors"]) + "</ul>")
    links = []
    if urls:
        links += [f"<a href='{urls['interim_pdf']}'>Interim paper (PDF)</a>", f"<a href='{urls['official_pdf']}'>Official paper (PDF)</a>",
                  f"<a href='{urls['repo']}'>Repository</a>"]
    if run_url:
        links.append(f"<a href='{esc(run_url)}'>Run log</a>")
    parts.append("<p>" + " &middot; ".join(links) + "</p>")
    return subject, text, "<html><body style='font-family:sans-serif;max-width:720px'>" + "".join(parts) + "</body></html>"


def _send(msg: MIMEMultipart) -> bool:
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
            server.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
            server.sendmail(config.GMAIL_ADDRESS, [config.NOTIFY_EMAIL_TO], msg.as_string())
        log.info("Email sent: %s", msg["Subject"])
        return True
    except Exception:
        log.exception("Failed to send email.")
        return False


def _deliver(subject: str, text: str, html_body: str, attach_pdf: bool) -> None:
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not (config.GMAIL_ADDRESS and config.GMAIL_APP_PASSWORD and config.NOTIFY_EMAIL_TO):
        (config.OUT_DIR / "email_preview.txt").write_text(f"Subject: {subject}\n\n{text}", encoding="utf-8")
        (config.OUT_DIR / "email_preview.html").write_text(html_body, encoding="utf-8")
        log.warning("Gmail credentials not set -- wrote out/email_preview.txt/.html instead of sending.")
        return
    msg = MIMEMultipart("mixed")
    msg["Subject"], msg["From"], msg["To"] = subject, config.GMAIL_ADDRESS, config.NOTIFY_EMAIL_TO
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text, "plain", "utf-8"))
    alt.attach(MIMEText(html_body, "html", "utf-8"))
    msg.attach(alt)
    pdf = config.INTERIM_PAPER_PATH.with_suffix(".pdf")
    if attach_pdf and pdf.exists() and pdf.stat().st_size < 20 * 1024 * 1024:
        part = MIMEApplication(pdf.read_bytes(), _subtype="pdf")
        part.add_header("Content-Disposition", "attachment", filename=pdf.name)
        msg.attach(part)
    if not _send(msg):
        sys.exit(1)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    run_url = os.environ.get("RUN_URL", "")
    if "--failure" in sys.argv:
        subject = "Games in Education review: RUN FAILED"
        text = ("The daily run failed before it could finish. Nothing was lost: the repository keeps all earlier results.\n\n"
                f"Run log: {run_url or '(see the Actions tab of the repository)'}")
        _deliver(subject, text, f"<p>{html.escape(text).replace(chr(10), '<br>')}</p>", attach_pdf=False)
        return
    summary_path = config.OUT_DIR / "run_summary.json"
    if not summary_path.exists():
        log.error("No run summary found at %s.", summary_path)
        sys.exit(1)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    subject, text, html_body = build(summary, os.environ.get("PR_URL", ""), run_url)
    _deliver(subject, text, html_body, attach_pdf=bool(summary["paper_changed"]))


if __name__ == "__main__":
    main()
