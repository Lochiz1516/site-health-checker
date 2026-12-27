import asyncio
import time

import httpx
import pytest

from site_health.crawler import RateLimiter, ScanError, extract_links

from .fake_site import HOME, FakeSite, page


def test_each_page_is_visited_once_even_when_links_form_a_loop():
    site = FakeSite({
        HOME: page('<a href="/a">A</a><a href="/a#top">A again</a>'),
        HOME + "a": page('<a href="/">Home</a><a href="/a">Self</a>'),
    })
    result = site.crawl()
    assert set(result.pages) == {HOME, HOME + "a"}
    assert site.count(HOME + "a") == 1


def test_robots_rules_are_respected():
    site = FakeSite({
        HOME + "robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /private"),
        HOME: page('<a href="/private/x">Secret</a>'),
    })
    result = site.crawl()
    assert result.blocked_by_robots == {HOME + "private/x"}
    assert site.count(HOME + "private/x") == 0


def test_site_that_disallows_everything_is_not_crawled():
    robots = httpx.Response(200, text="User-agent: *\nDisallow: /")
    with pytest.raises(ScanError, match="does not allow"):
        FakeSite({HOME: page(), HOME + "robots.txt": robots}).crawl()


def test_unreadable_robots_stops_the_scan():
    with pytest.raises(ScanError, match="503"):
        FakeSite({HOME: page(), HOME + "robots.txt": httpx.Response(503)}).crawl()


def test_page_limit_is_enforced_and_reported():
    links = "".join(f'<a href="/{n}">x</a>' for n in range(10))
    routes = {HOME: page(links)} | {f"{HOME}{n}": page() for n in range(10)}
    result = FakeSite(routes).crawl(max_pages=4)
    assert len(result.pages) == 4
    assert len(result.not_checked) == 7


def test_redirects_are_followed_and_loops_end():
    site = FakeSite({
        HOME: page('<a href="/old">Old</a><a href="/loop1">Loop</a>'),
        HOME + "old": httpx.Response(301, headers={"location": "/new"}),
        HOME + "new": page(),
        HOME + "loop1": httpx.Response(302, headers={"location": "/loop2"}),
        HOME + "loop2": httpx.Response(302, headers={"location": "/loop1"}),
    })
    result = site.crawl()
    assert result.pages[HOME + "new"].status == 200
    assert site.count(HOME + "loop1") == 1


def test_start_address_follows_redirect_to_the_real_site():
    site = FakeSite({
        "http://site.test/": httpx.Response(301, headers={"location": HOME}),
        HOME: page(),
    })
    assert site.crawl("http://site.test/").start_url == HOME


def test_external_link_is_retried_with_get_when_head_is_rejected():
    other = "https://other.test/"

    def no_head(request):
        return httpx.Response(405 if request.method == "HEAD" else 200)

    site = FakeSite({HOME: page(f'<a href="{other}">Other</a>'), other: no_head})
    assert site.crawl().external[other].status == 200
    assert [method for method, url in site.requests if url == other] == ["HEAD", "GET"]


def test_external_links_can_be_skipped():
    site = FakeSite({HOME: page('<a href="https://other.test/">Other</a>')})
    result = site.crawl(check_external=False)
    assert site.count("https://other.test/") == 0
    assert result.not_checked == {"https://other.test/"}


def test_one_failing_page_does_not_stop_the_scan():
    site = FakeSite({
        HOME: page('<a href="/bad">Bad</a><a href="/good">Good</a>'),
        HOME + "bad": httpx.ReadTimeout("too slow"),
        HOME + "good": page(),
    })
    result = site.crawl()
    assert result.pages[HOME + "bad"].error == "too slow"
    assert result.pages[HOME + "good"].status == 200


def test_unreachable_site_gives_a_clear_error():
    with pytest.raises(ScanError, match="Could not open"):
        FakeSite({HOME: httpx.ConnectError("no such host")}).crawl()


def test_base_tag_changes_relative_links():
    html = '<base href="/docs/"><a href="intro">Intro</a>'
    assert extract_links(html, HOME) == {HOME + "docs/intro"}


def test_rate_limiter_spaces_out_requests_to_one_host_only():
    async def timed(urls):
        limiter = RateLimiter(0.05)
        started = time.monotonic()
        await asyncio.gather(*(limiter.wait(url) for url in urls))
        return time.monotonic() - started

    assert asyncio.run(timed([HOME] * 4)) >= 0.14
    assert asyncio.run(timed([f"https://{n}.test/" for n in range(4)])) < 0.14
