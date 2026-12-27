"""Rules that turn a crawl into a list of issues."""

from __future__ import annotations

from collections import defaultdict

from bs4 import BeautifulSoup

from .models import HIGH, INFO, LINKS, LOW, MEDIUM, SECURITY, SEO, CrawlResult, Issue, Page
from .urls import normalise

SLOW_SECONDS = 2.0
# These usually mean "no robots" or "log in first", not that the link is broken.
UNCERTAIN_STATUSES = {401, 403, 405, 429, 999}


def run_checks(crawl: CrawlResult) -> list[Issue]:
    issues = check_links(crawl) + check_security(crawl) + check_site_files(crawl)
    titles: dict[str, list[str]] = defaultdict(list)
    descriptions: dict[str, list[str]] = defaultdict(list)
    for page in crawl.html_pages:
        soup = BeautifulSoup(page.html or "", "html.parser")
        issues += check_page(page, soup)
        if not is_noindex(page, soup) and not is_copy(page, soup):
            titles[get_title(soup)].append(page.url)
            descriptions[get_meta(soup, "description")].append(page.url)
    issues += find_duplicates(titles, "title")
    issues += find_duplicates(descriptions, "description")
    return issues


def check_links(crawl: CrawlResult) -> list[Issue]:
    issues = []
    groups = ((crawl.pages, "internal", HIGH), (crawl.external, "external", MEDIUM))
    for pages, kind, severity in groups:
        for page in pages.values():
            sources = sorted(crawl.found_on.get(page.url, ()))
            where = f" Linked from {sources[0]}" if sources else ""
            if len(sources) > 1:
                where += f" and {len(sources) - 1} more"
            if page.error:
                problem = f"No valid response ({page.error})."
            elif page.status is not None and page.status >= 400:
                problem = f"Returned HTTP {page.status}."
            else:
                continue
            if page.status in UNCERTAIN_STATUSES:
                issues.append(
                    Issue(f"unverified-{kind}-link", LINKS, INFO, page.url, problem + where,
                          "Open this link yourself: the server refused an automated check.")
                )
            else:
                issues.append(
                    Issue(f"broken-{kind}-link", LINKS, severity, page.url, problem + where,
                          "Correct the link, remove it, or restore the missing page.")
                )
    return issues


def check_page(page: Page, soup: BeautifulSoup) -> list[Issue]:
    issues = []

    def add(code: str, severity: str, message: str, fix: str, category: str = SEO) -> None:
        issues.append(Issue(code, category, severity, page.url, message, fix))

    if is_noindex(page, soup):
        add("noindex", INFO, "This page asks search engines not to list it.",
            "Remove the noindex rule if the page should appear in search results.")
    else:
        title = get_title(soup)
        if not title:
            add("missing-title", HIGH, "The page has no title.",
                "Add a unique <title> that describes the page.")
        elif len(title) > 60:
            add("long-title", LOW, f"The title is {len(title)} characters long.",
                "Aim for about 60 characters or fewer so it is less likely to be cut off.")
        if not get_meta(soup, "description"):
            add("missing-description", MEDIUM, "The page has no meta description.",
                'Add <meta name="description"> with a one or two sentence summary.')
        if not soup.find("link", rel="canonical"):
            add("missing-canonical", INFO, "The page has no canonical link.",
                'Consider <link rel="canonical"> if the page has more than one address.')

    headings = len(soup.find_all("h1"))
    if headings == 0:
        add("missing-h1", MEDIUM, "The page has no main heading.", "Add one descriptive <h1>.")
    elif headings > 1:
        add("multiple-h1", LOW, f"The page has {headings} main headings.",
            "Use one <h1>, and <h2> or lower for the sections.")

    html_tag = soup.find("html")
    if not html_tag or not html_tag.get("lang"):
        add("missing-lang", LOW, "The page does not state its language.",
            'Add a language, for example <html lang="en">.')
    if not get_meta(soup, "viewport"):
        add("missing-viewport", MEDIUM, "The page has no mobile viewport setting.",
            'Add <meta name="viewport" content="width=device-width, initial-scale=1">.')
    # alt="" is correct for decorative images, so only a missing attribute counts.
    no_alt = sum(1 for image in soup.find_all("img") if image.get("alt") is None)
    if no_alt:
        add("missing-alt", MEDIUM, f"{no_alt} image(s) have no alt attribute.",
            'Describe each image in alt text, or use alt="" if it is decorative.')
    if page.seconds > SLOW_SECONDS:
        add("slow-response", LOW, f"The server took {page.seconds:.1f} seconds to respond.",
            "Look at caching, hosting and slow database queries.")

    if page.url.startswith("https://"):
        insecure = [
            tag for tag in soup.find_all(["img", "script", "iframe", "audio", "video", "source"])
            if str(tag.get("src", "")).lower().startswith("http://")
        ]
        if insecure:
            add("mixed-content", MEDIUM, f"{len(insecure)} resource(s) load over insecure HTTP.",
                "Load every image, script and frame over https://.", SECURITY)
    return issues


def check_security(crawl: CrawlResult) -> list[Issue]:
    """Check the home page's headers, which normally apply to the whole site."""
    page = crawl.pages[crawl.start_url]
    headers = {name.lower(): value for name, value in page.headers.items()}
    https = page.url.startswith("https://")
    policy = headers.get("content-security-policy", "")
    issues = []

    def add(code: str, severity: str, message: str, fix: str) -> None:
        issues.append(Issue(code, SECURITY, severity, page.url, message, fix))

    if not https:
        add("no-https", HIGH, "The site does not use HTTPS.",
            "Install a certificate and redirect all HTTP traffic to HTTPS.")
    elif "strict-transport-security" not in headers:
        add("missing-hsts", MEDIUM, "Strict-Transport-Security is missing.",
            "Add this header so that browsers always use HTTPS for the site.")
    if not policy:
        add("missing-csp", MEDIUM, "Content-Security-Policy is missing.",
            "Add a policy listing trusted sources, to limit the damage of injected scripts.")
    if "x-frame-options" not in headers and "frame-ancestors" not in policy.lower():
        add("missing-frame-protection", MEDIUM, "Other sites can show this site in a frame.",
            "Add frame-ancestors 'self' to the Content-Security-Policy to prevent clickjacking.")
    if headers.get("x-content-type-options", "").strip().lower() != "nosniff":
        add("missing-nosniff", LOW, "X-Content-Type-Options is not set to nosniff.",
            "Add X-Content-Type-Options: nosniff.")
    if "referrer-policy" not in headers:
        add("missing-referrer-policy", LOW, "Referrer-Policy is missing.",
            "Add Referrer-Policy: strict-origin-when-cross-origin.")
    if https:
        for cookie in page.cookies:
            attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
            if "secure" not in attributes:
                name = cookie.split("=")[0].strip()
                add("insecure-cookie", MEDIUM, f"The cookie '{name}' has no Secure attribute.",
                    "Set Secure so that the cookie is never sent over plain HTTP.")
    return issues


def check_site_files(crawl: CrawlResult) -> list[Issue]:
    issues = []
    if not crawl.has_robots:
        issues.append(Issue("missing-robots", SEO, LOW, crawl.start_url, "No robots.txt was found.",
                            "Add a robots.txt file at the top level of the site."))
    if not crawl.has_sitemap:
        issues.append(Issue("missing-sitemap", SEO, LOW, crawl.start_url, "No sitemap was found.",
                            "Add sitemap.xml and mention it in robots.txt."))
    return issues


def find_duplicates(values: dict[str, list[str]], kind: str) -> list[Issue]:
    return [
        Issue(f"duplicate-{kind}", SEO, MEDIUM, url,
              f"This {kind} is used on {len(urls)} pages.", f"Write a unique {kind} for each page.")
        for value, urls in values.items() if value and len(urls) > 1
        for url in urls
    ]


def get_title(soup: BeautifulSoup) -> str:
    # Look in <head> first: inline SVG images can contain <title> tags too.
    tag = (soup.head or soup).find("title")
    return " ".join(tag.get_text().split()) if tag else ""


def get_meta(soup: BeautifulSoup, name: str) -> str:
    for tag in soup.find_all("meta"):
        if str(tag.get("name", "")).lower() == name:
            return " ".join(str(tag.get("content", "")).split())
    return ""


def is_noindex(page: Page, soup: BeautifulSoup) -> bool:
    rules = get_meta(soup, "robots") + " " + page.headers.get("x-robots-tag", "")
    return "noindex" in rules.lower()


def is_copy(page: Page, soup: BeautifulSoup) -> bool:
    """True if the page's canonical link names another address as the original."""
    tag = soup.find("link", rel="canonical", href=True)
    original = normalise(tag["href"], page.url) if tag else None
    return original is not None and original != page.url
