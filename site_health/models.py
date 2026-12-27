"""Plain data classes shared by every other module."""

from __future__ import annotations

from dataclasses import dataclass, field

HIGH, MEDIUM, LOW, INFO = "high", "medium", "low", "info"
LINKS, SEO, SECURITY = "links", "seo", "security"


@dataclass(frozen=True)
class Issue:
    """One problem found at one URL."""

    code: str
    category: str
    severity: str
    url: str
    message: str
    fix: str


@dataclass
class Page:
    """The result of requesting one URL. `html` is only kept for HTML pages."""

    url: str
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    cookies: list[str] = field(default_factory=list)
    html: str | None = None
    error: str | None = None
    seconds: float = 0.0


@dataclass
class CrawlResult:
    start_url: str
    pages: dict[str, Page] = field(default_factory=dict)
    external: dict[str, Page] = field(default_factory=dict)
    # Maps each link to the set of pages it was found on.
    found_on: dict[str, set[str]] = field(default_factory=dict)
    blocked_by_robots: set[str] = field(default_factory=set)
    # Links that were found but not requested because a limit was reached.
    not_checked: set[str] = field(default_factory=set)
    has_robots: bool = False
    has_sitemap: bool = False
    seconds: float = 0.0

    @property
    def html_pages(self) -> list[Page]:
        return [p for p in self.pages.values() if p.status == 200 and p.html is not None]
