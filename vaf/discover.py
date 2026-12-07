"""Cherche les flux RSS/Atom annoncés par une page web.

    python -m vaf.discover https://www.exemple.gouv.fr

Lit les balises <link rel="alternate" type="application/rss+xml"> et les liens
dont l'adresse évoque un flux (rss, atom, feed), puis vérifie chacun.
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from urllib.parse import urljoin

import feedparser
import requests

from .fetch import TIMEOUT, USER_AGENT

_FEED_TYPES = {"application/rss+xml", "application/atom+xml", "application/feed+json"}
_FEEDISH = re.compile(r"(rss|atom|feed|flux)", re.I)


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        href = a.get("href")
        if not href:
            return
        if tag == "link" and (a.get("type") or "").lower() in _FEED_TYPES:
            self.found.append((href, a.get("title") or "<link>"))
        elif tag == "a" and _FEEDISH.search(href):
            self.found.append((href, "<a>"))


def discover(page_url: str) -> list[tuple[str, str, int]]:
    headers = {"User-Agent": USER_AGENT}
    resp = requests.get(page_url, headers=headers, timeout=TIMEOUT)
    parser = _Links()
    parser.feed(resp.text)
    out, seen = [], set()
    for href, label in parser.found:
        url = urljoin(resp.url, href)
        if url in seen or not url.startswith("http"):
            continue
        seen.add(url)
        try:
            r = requests.get(url, headers=headers, timeout=TIMEOUT)
            n = len(feedparser.parse(r.content).entries) if r.ok else 0
        except requests.RequestException:
            n = -1
        out.append((url, label, n))
    return out


def main(argv: list[str] | None = None) -> int:
    for page in argv if argv is not None else sys.argv[1:]:
        print(f"## {page}")
        try:
            for url, label, n in discover(page):
                print(f"- {'✅' if n > 0 else '❌'} {url} ({label}, {n} entrées)")
        except requests.RequestException as exc:
            print(f"- erreur : {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
