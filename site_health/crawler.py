"""An asynchronous, polite website crawler."""

from __future__ import annotations

import asyncio
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from .models import CrawlResult, Page
from .urls import normalise, site_key

USER_AGENT = "site-health-checker/1.0"
MAX_BYTES = 3_000_000
REDIRECTS = {301, 302, 303, 307, 308}
REQUEST_ERRORS = (httpx.HTTPError, httpx.InvalidURL)


class ScanError(Exception):
    """The scan cannot continue, for example because the site is unreachable."""


class RateLimiter:
    """Leave at least `delay` seconds between requests to the same host."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self._next_slot: dict[str, float] = {}

    async def wait(self, url: str) -> None:
        # There is no `await` between reading and writing the slot, so two
        # tasks can never reserve the same one.
        host = urlsplit(url).netloc
        now = time.monotonic()
        slot = max(now, self._next_slot.get(host, 0.0))
        self._next_slot[host] = slot + self.delay
        await asyncio.sleep(slot - now)


def extract_links(html: str, page_url: str) -> set[str]:
    """Return every http(s) link on a page as a normalised absolute URL."""
    soup = BeautifulSoup(html, "html.parser")
    base_tag = soup.find("base", href=True)
    base = page_url
    if base_tag:
        base = normalise(base_tag["href"], page_url) or page_url
    links = (normalise(a["href"], base) for a in soup.find_all("a", href=True))
    return {link for link in links if link}


class Crawler:
    def __init__(
        self,
        max_pages: int = 100,
        concurrency: int = 5,
        delay: float = 0.2,
        timeout: float = 10.0,
        check_external: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,  # replaced in tests
    ) -> None:
        self.max_pages = max_pages
        self.timeout = timeout
        self.check_external = check_external
        self.transport = transport
        self.limiter = RateLimiter(delay)
        self.slots = asyncio.Semaphore(concurrency)

    async def crawl(self, start_url: str) -> CrawlResult:
        started = time.monotonic()
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, timeout=self.timeout, transport=self.transport
        ) as client:
            self.client = client
            start = await self._resolve_start(start_url)
            result = CrawlResult(start_url=start)
            robots = await self._load_robots(result)
            if not robots.can_fetch(USER_AGENT, start):
                raise ScanError(f"robots.txt does not allow crawling {start}")
            await self._crawl_site(result, robots)
            if self.check_external:
                await self._check_external(result)
            else:
                result.not_checked |= set(result.external)
                result.external = {}
        result.seconds = time.monotonic() - started
        return result

    async def _resolve_start(self, start_url: str) -> str:
        """Follow redirects once so we crawl the site's real address."""
        try:
            await self.limiter.wait(start_url)
            async with self.client.stream("GET", start_url, follow_redirects=True) as response:
                if response.status_code >= 400:
                    raise ScanError(f"{start_url} returned HTTP {response.status_code}")
                return normalise(str(response.url)) or start_url
        except REQUEST_ERRORS as error:
            raise ScanError(f"Could not open {start_url}: {describe(error)}") from error

    async def _load_robots(self, result: CrawlResult) -> RobotFileParser:
        url = urljoin(result.start_url, "/robots.txt")
        parser = RobotFileParser(url)
        try:
            await self.limiter.wait(url)
            response = await self.client.get(url, follow_redirects=True)
        except REQUEST_ERRORS as error:
            raise ScanError(f"Could not read {url}: {describe(error)}") from error
        if response.status_code >= 500:
            # The usual convention: if the rules exist but cannot be read, stay out.
            raise ScanError(f"{url} returned HTTP {response.status_code}, so crawling is unsafe")

        result.has_robots = response.status_code == 200
        parser.parse(response.text.splitlines() if result.has_robots else [])
        crawl_delay = parser.crawl_delay(USER_AGENT)
        if crawl_delay:
            self.limiter.delay = max(self.limiter.delay, float(crawl_delay))

        if parser.site_maps():
            result.has_sitemap = True
        else:
            sitemap = await self._fetch(urljoin(result.start_url, "/sitemap.xml"))
            result.has_sitemap = sitemap.status == 200
        return parser

    async def _crawl_site(self, result: CrawlResult, robots: RobotFileParser) -> None:
        """Breadth-first search: fetch one wave of pages, then the links they contain."""
        site = site_key(result.start_url)
        seen = {result.start_url}
        wave = [result.start_url]
        while wave:
            pages = await asyncio.gather(*(self._fetch(url) for url in wave))
            wave = []
            for page in pages:
                result.pages[page.url] = page
                for link in sorted(self._links_from(page)):
                    result.found_on.setdefault(link, set()).add(page.url)
                    if site_key(link) != site:
                        result.external.setdefault(link, Page(link))
                    elif link in seen or link in result.blocked_by_robots:
                        continue
                    elif not robots.can_fetch(USER_AGENT, link):
                        result.blocked_by_robots.add(link)
                    elif len(seen) >= self.max_pages:
                        result.not_checked.add(link)
                    else:
                        seen.add(link)
                        wave.append(link)

    @staticmethod
    def _links_from(page: Page) -> set[str]:
        if page.status in REDIRECTS:
            target = normalise(page.headers.get("location", ""), page.url)
            return {target} if target else set()
        return extract_links(page.html, page.url) if page.html else set()

    async def _fetch(self, url: str) -> Page:
        """Request a URL. Failures are recorded on the page, not raised."""
        page = Page(url)
        async with self.slots:
            await self.limiter.wait(url)
            started = time.monotonic()
            try:
                async with self.client.stream("GET", url) as response:
                    page.seconds = time.monotonic() - started
                    page.status = response.status_code
                    page.headers = dict(response.headers)
                    page.cookies = response.headers.get_list("set-cookie")
                    if "text/html" in response.headers.get("content-type", "").lower():
                        page.html = await read_limited(response)
            except REQUEST_ERRORS as error:
                page.error = describe(error)
        return page

    async def _check_external(self, result: CrawlResult) -> None:
        urls = sorted(result.external)
        result.not_checked |= set(urls[self.max_pages :])
        checked = await asyncio.gather(*(self._probe(u) for u in urls[: self.max_pages]))
        result.external = {page.url: page for page in checked}

    async def _probe(self, url: str) -> Page:
        """Check that another site's link works without downloading the page."""
        page = Page(url)
        async with self.slots:
            for method in ("HEAD", "GET"):  # some servers reject HEAD, so retry with GET
                await self.limiter.wait(url)
                try:
                    async with self.client.stream(method, url, follow_redirects=True) as response:
                        page.status, page.error = response.status_code, None
                except REQUEST_ERRORS as error:
                    page.status, page.error = None, describe(error)
                if page.status is not None and page.status < 400:
                    break
        return page


async def read_limited(response: httpx.Response) -> str:
    """Read at most MAX_BYTES so that one huge page cannot fill the memory."""
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) >= MAX_BYTES:
            break
    try:
        return bytes(body[:MAX_BYTES]).decode(response.encoding or "utf-8", errors="replace")
    except LookupError:  # the server named an encoding that does not exist
        return bytes(body[:MAX_BYTES]).decode("utf-8", errors="replace")


def describe(error: Exception) -> str:
    return str(error) or type(error).__name__
