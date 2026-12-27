"""Helpers for cleaning and comparing URLs."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit, urlunsplit

DEFAULT_PORTS = {"http": 80, "https": 443}


def normalise(url: str, base: str | None = None) -> str | None:
    """Return a tidy absolute http(s) URL, or None if it is not one.

    Two spellings of the same address must give the same result, because the
    crawler uses this value to avoid visiting a page twice.
    """
    try:
        parts = urlsplit(urljoin(base, url.strip()) if base else url.strip())
        scheme, host, port = parts.scheme.lower(), parts.hostname, parts.port
    except ValueError:  # for example an invalid port or IPv6 address
        return None
    if scheme not in DEFAULT_PORTS or not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    if port and port != DEFAULT_PORTS[scheme]:
        host = f"{host}:{port}"
    # The #fragment is dropped: it points inside a page, not to another page.
    return urlunsplit((scheme, host, parts.path or "/", parts.query, ""))


def site_key(url: str) -> str:
    """Identify a site, treating www.example.com and example.com as the same."""
    return urlsplit(url).netloc.removeprefix("www.")
