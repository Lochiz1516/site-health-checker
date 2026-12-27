"""Write scan results as terminal text or as a single HTML file."""

from __future__ import annotations

from collections import Counter
from html import escape
from itertools import groupby

SEVERITIES = ("high", "medium", "low", "info")
NAMES = {"overall": "Overall", "links": "Links", "seo": "SEO", "security": "Security"}


def rating(score: int) -> str:
    return "Good" if score >= 80 else "Needs work" if score >= 50 else "Poor"


def coverage(scan: dict) -> str:
    text = f"Pages analysed: {len(scan['pages'])}, URLs checked: {len(scan['checked'])}"
    if scan["not_checked"]:
        text += f", links not checked: {len(scan['not_checked'])}"
    if scan["blocked_by_robots"]:
        text += f", blocked by robots.txt: {len(scan['blocked_by_robots'])}"
    return text


def change_summary(change: dict) -> str:
    text = (
        f"Since {change['previous_date']}: score {change['score_change']:+d}, "
        f"{len(change['new'])} new, {len(change['fixed'])} fixed"
    )
    if change["not_rechecked"]:
        text += f", {len(change['not_rechecked'])} not rechecked"
    return text


def text_report(scan: dict, change: dict | None) -> str:
    lines = [f"Site health: {scan['url']}", coverage(scan) + f" in {scan['seconds']}s", ""]
    for key, name in NAMES.items():
        score = scan["scores"][key]
        lines.append(f"  {name:<9} {score:>3}/100  {rating(score)}")
    counts = Counter(issue["severity"] for issue in scan["issues"])
    lines += ["", "Issues: " + ", ".join(f"{counts[s]} {s}" for s in SEVERITIES)]
    by_code = Counter((i["severity"], i["code"]) for i in scan["issues"])
    lines += [f"  [{sev}] {code} x{n}" for (sev, code), n in by_code.items() if sev != "info"]
    if change:
        lines += ["", change_summary(change)]
    return "\n".join(lines)


STYLE = """
:root{color-scheme:light dark;--bg:#f6f7f5;--card:#fff;--ink:#1d2421;--soft:#5b6660;--line:#dde2de;
--good:#1d7a4c;--warn:#96610a;--bad:#b3352b}
@media(prefers-color-scheme:dark){:root{--bg:#141816;--card:#1d2320;--ink:#e8ece9;--soft:#a3aea8;
--line:#333b37;--good:#62c892;--warn:#e0ac55;--bad:#f0857b}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:960px;margin:auto;padding:32px 16px}
h1{font-size:1.7rem;margin:0;overflow-wrap:anywhere}h2{font-size:1.2rem;margin:32px 0 12px}
p{margin:6px 0}.soft{color:var(--soft)}a{color:inherit;overflow-wrap:anywhere}
.scores{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;
margin-top:24px}
.card,details{background:var(--card);
border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.card b{display:block;font-size:2rem;line-height:1.2}details{margin-bottom:8px}
summary{cursor:pointer}summary strong{margin:0 6px}li{margin:8px 0}ul{padding-left:20px}
.good,.info{color:var(--good)}.warn,.medium{color:var(--warn)}.bad,.high{color:var(--bad)}
.low,.info{color:var(--soft)}.tag{font-weight:600}
"""


def issue_items(issues: list[dict]) -> str:
    # Everything from the scanned site is escaped, so it cannot run in the report.
    return "".join(
        f'<li><a href="{escape(i["url"])}" rel="noopener noreferrer">{escape(i["url"])}</a>'
        f"<br>{escape(i['message'])}</li>"
        for i in issues
    )


def issue_groups(issues: list[dict]) -> str:
    html = []
    for (severity, code), group in groupby(issues, key=lambda i: (i["severity"], i["code"])):
        items = list(group)
        title = escape(code.replace("-", " ").capitalize())
        html.append(
            f'<details{" open" if severity == "high" else ""}><summary>'
            f'<span class="tag {severity}">{severity.capitalize()}</span>'
            f'<strong>{title}</strong><span class="soft">({len(items)})</span></summary>'
            f"<p><b>How to fix:</b> {escape(items[0]['fix'])}</p>"
            f"<ul>{issue_items(items)}</ul></details>"
        )
    return "".join(html) or "<p>No issues found.</p>"


def html_report(scan: dict, change: dict | None) -> str:
    cards = []
    for key, name in NAMES.items():
        score = scan["scores"][key]
        label = rating(score)
        colour = {"Good": "good", "Needs work": "warn", "Poor": "bad"}[label]
        cards.append(
            f'<div class="card">{name}<b class="{colour}">{score}</b>'
            f'<span class="soft">{label}</span></div>'
        )
    changes = ""
    if change:
        changes = f"<h2>Changes</h2><p>{escape(change_summary(change))}</p>"
        for key, name in (("new", "New issues"), ("fixed", "Fixed issues")):
            if change[key]:
                changes += (
                    f"<details><summary>{name} ({len(change[key])})</summary>"
                    f"<ul>{issue_items(change[key])}</ul></details>"
                )
    url = escape(scan["url"])
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Site health: {url}</title>
<style>{STYLE}</style>
</head>
<body><main>
<h1>Site health: {url}</h1>
<p class="soft">Scanned {escape(scan["scanned_at"])}. {coverage(scan)}.</p>
<div class="scores">{"".join(cards)}</div>
{changes}
<h2>Issues</h2>
{issue_groups(scan["issues"])}
<p class="soft">Automated checks cannot find every problem. This is not a full security audit.</p>
</main></body>
</html>
"""
