"""Save scans as JSON and compare a scan with the one before it."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .models import LINKS, CrawlResult, Issue

FORMAT_VERSION = 1


def build_scan(
    crawl: CrawlResult, issues: list[Issue], scores: dict[str, int], scanned_at: str
) -> dict:
    """Collect everything the reports need into one JSON-friendly dictionary."""
    order = ("high", "medium", "low", "info")
    ranked = sorted(issues, key=lambda i: (order.index(i.severity), i.code, i.url))
    return {
        "format": FORMAT_VERSION,
        "url": crawl.start_url,
        "scanned_at": scanned_at,
        "seconds": round(crawl.seconds, 1),
        "scores": scores,
        "issues": [asdict(issue) for issue in ranked],
        "pages": sorted(page.url for page in crawl.html_pages),
        "checked": sorted([*crawl.pages, *crawl.external]),
        "not_checked": sorted(crawl.not_checked),
        "blocked_by_robots": sorted(crawl.blocked_by_robots),
    }


def load_previous(folder: Path, url: str) -> dict | None:
    """Return the newest readable scan of the same site, if there is one."""
    # File names start with the date and time, so sorting puts the newest last.
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            scan = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(scan, dict) and scan.get("format") == FORMAT_VERSION and scan["url"] == url:
            return scan
    return None


def compare(old: dict, new: dict) -> dict:
    """List new and fixed issues.

    An issue that disappeared only counts as fixed if this scan really looked at
    that URL again. Otherwise a smaller scan would seem to fix problems.
    """
    old_issues = {(i["code"], i["url"]): i for i in old["issues"]}
    new_issues = {(i["code"], i["url"]): i for i in new["issues"]}
    pages, checked = set(new["pages"]), set(new["checked"])
    fixed, not_rechecked = [], []
    for key, issue in old_issues.items():
        if key in new_issues:
            continue
        url = issue["url"]
        if url in pages or (url in checked and issue["category"] == LINKS):
            looked_again = True
        else:
            # The URL is gone. That is only certain if nothing was left out.
            looked_again = url not in checked and not new["not_checked"]
        (fixed if looked_again else not_rechecked).append(issue)
    return {
        "previous_date": old["scanned_at"],
        "score_change": new["scores"]["overall"] - old["scores"]["overall"],
        "new": [issue for key, issue in new_issues.items() if key not in old_issues],
        "fixed": fixed,
        "not_rechecked": not_rechecked,
    }
