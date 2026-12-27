import pytest

from site_health.urls import normalise, site_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("HTTPS://Example.COM", "https://example.com/"),
        ("https://example.com:443/a#part", "https://example.com/a"),
        ("http://example.com:8080/a?b=1", "http://example.com:8080/a?b=1"),
        ("http://[::1]:8000/", "http://[::1]:8000/"),
        ("mailto:someone@example.com", None),
        ("javascript:void(0)", None),
        ("https://example.com:notaport/", None),
        ("", None),
    ],
)
def test_normalise(raw, expected):
    assert normalise(raw) == expected


def test_relative_links_use_the_page_address():
    assert normalise("../c", "https://example.com/a/b/") == "https://example.com/a/c"


def test_www_is_the_same_site_but_subdomains_are_not():
    assert site_key("https://www.example.com/") == site_key("http://example.com/")
    assert site_key("https://blog.example.com/") != site_key("https://example.com/")
