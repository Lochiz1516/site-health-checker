import httpx

from site_health.checks import run_checks

from .fake_site import HOME, FakeSite, page

SECURE = {
    "strict-transport-security": "max-age=31536000",
    "content-security-policy": "default-src 'self'; frame-ancestors 'self'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}


def codes(routes, url=None, **options):
    issues = run_checks(FakeSite(routes).crawl(**options))
    return {i.code for i in issues if url is None or i.url == url}


def secure(response):
    response.headers.update(SECURE)
    return response


def test_healthy_page_has_no_issues():
    home = secure(page(head='<link rel="canonical" href="/">'))
    assert codes({HOME: home}) == set()


def test_empty_page_reports_missing_basics():
    found = codes({HOME: httpx.Response(200, html="<p>Hi</p>")})
    assert {"missing-title", "missing-description", "missing-h1", "missing-lang",
            "missing-viewport", "missing-hsts", "missing-csp", "missing-nosniff",
            "missing-frame-protection", "missing-referrer-policy"} <= found


def test_broken_and_uncertain_links_are_kept_apart():
    routes = {
        HOME: page('<a href="/gone">1</a><a href="https://a.test/">2</a>'
                   '<a href="https://b.test/">3</a>'),
        "https://b.test/": httpx.Response(403),
    }
    issues = {i.url: i for i in run_checks(FakeSite(routes).crawl())}
    assert issues[HOME + "gone"].code == "broken-internal-link"
    assert HOME in issues[HOME + "gone"].message
    assert issues["https://a.test/"].code == "broken-external-link"
    assert issues["https://b.test/"].code == "unverified-external-link"


def test_duplicate_titles():
    routes = {
        HOME: page('<a href="/a">A</a><a href="/b">B</a>', title="Same", description="1"),
        HOME + "a": page(title="Same", description="2"),
        HOME + "b": page(title="Different", description="3"),
    }
    assert "duplicate-title" in codes(routes, HOME + "a")
    assert "duplicate-title" not in codes(routes, HOME + "b")
    assert "duplicate-description" not in codes(routes)


def test_page_with_canonical_link_to_the_original_is_not_a_duplicate():
    head = '<link rel="canonical" href="/">'
    routes = {HOME: page('<a href="/index.html">Home</a>', head=head),
              HOME + "index.html": page(head=head)}
    assert not {"duplicate-title", "duplicate-description"} & codes(routes)


def test_empty_alt_is_allowed_but_missing_alt_is_not():
    assert "missing-alt" not in codes({HOME: page('<img src="/x.png" alt="">')})
    assert "missing-alt" in codes({HOME: page('<img src="/x.png">')})


def test_noindex_page_does_not_need_a_title():
    found = codes({HOME: page(title="", head='<meta name="ROBOTS" content="noindex">')})
    assert "noindex" in found
    assert "missing-title" not in found


def test_mixed_content_and_insecure_cookie():
    home = page('<img alt="" src="http://site.test/x.png">')
    home.headers["set-cookie"] = "id=1; HttpOnly"
    assert {"mixed-content", "insecure-cookie"} <= codes({HOME: home})


def test_http_site_is_reported():
    routes = {"http://site.test/": page(), "http://site.test/robots.txt": httpx.Response(404)}
    found = codes(routes, start="http://site.test/")
    assert {"no-https", "missing-robots", "missing-sitemap"} <= found
    assert "missing-hsts" not in found
