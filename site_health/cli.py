"""Command-line interface."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from .checks import run_checks
from .crawler import Crawler, ScanError
from .history import build_scan, compare, load_previous
from .report import html_report, text_report
from .scoring import calculate_scores
from .urls import normalise, site_key


def number(kind: type, minimum: float, maximum: float = float("inf")):
    def parse(text: str):
        value = kind(text)
        if not minimum <= value <= maximum:
            raise argparse.ArgumentTypeError(f"{text} is outside the allowed range")
        return value

    parse.__name__ = kind.__name__  # used by argparse in its error messages
    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="site-health",
        description="Check a website for broken links, SEO problems and weak security headers.",
    )
    parser.add_argument("url", help="website to scan, for example https://example.com")
    parser.add_argument("--max-pages", type=number(int, 1), default=100,
                        help="most internal URLs, and most external links, to check (default 100)")
    parser.add_argument("--concurrency", type=number(int, 1, 20), default=5,
                        help="requests in progress at once, 1 to 20 (default 5)")
    parser.add_argument("--delay", type=number(float, 0, 60), default=0.2,
                        help="seconds between requests to the same host (default 0.2)")
    parser.add_argument("--timeout", type=number(float, 0.1, 300), default=10,
                        help="seconds to wait for a response (default 10)")
    parser.add_argument("--no-external", action="store_true", help="skip links to other sites")
    parser.add_argument("--output", type=Path, default=Path("reports"),
                        help="folder for reports (default: reports)")
    parser.add_argument("--fail-under", type=number(int, 0, 100), metavar="SCORE",
                        help="exit with code 1 if the overall score is lower than this")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    url = normalise(args.url if "://" in args.url else f"https://{args.url}")
    if not url:
        print("Error: enter a web address such as https://example.com", file=sys.stderr)
        return 2

    crawler = Crawler(args.max_pages, args.concurrency, args.delay, args.timeout,
                      not args.no_external)
    try:
        crawl = asyncio.run(crawler.crawl(url))
        if not crawl.html_pages:
            raise ScanError(f"No HTML pages could be read at {crawl.start_url}")
    except ScanError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Scan cancelled.", file=sys.stderr)
        return 130

    issues = run_checks(crawl)
    scores = calculate_scores(issues, len(crawl.html_pages))
    now = datetime.now(timezone.utc)
    scan = build_scan(crawl, issues, scores, now.strftime("%Y-%m-%d %H:%M UTC"))

    folder = args.output / re.sub(r"[^a-z0-9.-]", "_", site_key(crawl.start_url))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        previous = load_previous(folder, crawl.start_url)
        change = compare(previous, scan) if previous else None
        name = now.strftime("%Y%m%d-%H%M%S-%f")
        html_path = folder / f"{name}.html"
        html_path.write_text(html_report(scan, change), encoding="utf-8")
        (folder / f"{name}.json").write_text(json.dumps(scan, indent=2), encoding="utf-8")
    except OSError as error:
        print(f"Error: could not save the report: {error}", file=sys.stderr)
        return 2

    print(text_report(scan, change))
    print(f"\nFull report: {html_path}")
    return 1 if args.fail_under is not None and scores["overall"] < args.fail_under else 0
