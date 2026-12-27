"""A pretend website, so the tests never touch the real internet."""

import asyncio

import httpx

from site_health.crawler import Crawler

HOME = "https://site.test/"


def page(body="", title="A page", description="About it", head=""):
    return httpx.Response(200, html=(
        f'<html lang="en"><head><title>{title}</title>'
        f'<meta name="description" content="{description}">'
        f'<meta name="viewport" content="width=device-width">{head}</head>'
        f"<body><h1>Hello</h1>{body}</body></html>"
    ))


class FakeSite:
    """Answers requests from a dictionary and remembers what was requested."""

    def __init__(self, routes):
        self.routes = {
            "https://site.test/robots.txt": httpx.Response(200, text="User-agent: *\nAllow: /"),
            "https://site.test/sitemap.xml": httpx.Response(200, text="<urlset/>"),
            **routes,
        }
        self.requests = []

    def handle(self, request):
        url = str(request.url)
        self.requests.append((request.method, url))
        answer = self.routes.get(url, httpx.Response(404))
        if callable(answer):
            answer = answer(request)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)

    def count(self, url):
        return sum(1 for _, requested in self.requests if requested == url)

    def crawl(self, start=HOME, **options):
        options = {"delay": 0, **options}
        crawler = Crawler(transport=httpx.MockTransport(self.handle), **options)
        return asyncio.run(crawler.crawl(start))
