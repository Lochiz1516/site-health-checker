"""Turn issues into a score out of 100.

Each category starts at 100. Every *kind* of problem removes points once, based
on its severity and on how much of the site it affects. A problem on one page
costs half its points; a problem on every page costs all of them.
"""

from __future__ import annotations

from collections import defaultdict

from .models import HIGH, INFO, LINKS, LOW, MEDIUM, SECURITY, SEO, Issue

POINTS = {HIGH: 40, MEDIUM: 20, LOW: 8, INFO: 0}
WEIGHTS = {LINKS: 0.35, SEO: 0.35, SECURITY: 0.30}


def calculate_scores(issues: list[Issue], page_count: int) -> dict[str, int]:
    affected: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for issue in issues:
        affected[issue.category, issue.code, issue.severity].add(issue.url)

    lost = dict.fromkeys(WEIGHTS, 0.0)
    for (category, _code, severity), urls in affected.items():
        # Security headers are checked once but apply to the whole site.
        share = 1.0 if category == SECURITY else min(1.0, len(urls) / max(page_count, 1))
        lost[category] += POINTS[severity] * (0.5 + 0.5 * share)

    scores = {category: max(0, round(100 - points)) for category, points in lost.items()}
    scores["overall"] = round(sum(scores[c] * weight for c, weight in WEIGHTS.items()))
    return scores
