"""Téléchargement et lecture d'un flux RSS/Atom."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

import feedparser
import requests

from .config import Feed, Theme
from .model import (
    SUMMARY_MAX_CHARS,
    Article,
    article_id,
    assign_themes,
    clean_text,
    fold,
    to_iso,
)

USER_AGENT = "Mozilla/5.0 (compatible; VAF-veille/0.1; agregateur RSS personnel)"
TIMEOUT = 30


@dataclass
class FetchResult:
    feed_id: str
    ok: bool
    http_status: int | None = None
    error: str | None = None
    not_modified: bool = False
    etag: str | None = None
    last_modified: str | None = None
    feed_title: str | None = None
    articles: list[Article] = field(default_factory=list)


def _entry_date(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key)
        if value:
            return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
    return None


def parse_feed(content: bytes, feed: Feed, themes: tuple[Theme, ...], collected_at: str,
               base_url: str | None = None) -> tuple[str | None, list[Article], str | None]:
    """Analyse le contenu d'un flux. Renvoie (titre du flux, articles, erreur)."""
    parsed = feedparser.parse(content, response_headers={"content-location": base_url or feed.url})
    if parsed.bozo and not parsed.entries:
        return None, [], f"flux illisible : {parsed.get('bozo_exception')!r}"[:300]

    articles = []
    now = datetime.now(timezone.utc)
    keep_url = re.compile(feed.url_pattern) if feed.url_pattern else None
    keep_text = re.compile(feed.text_pattern) if feed.text_pattern else None
    for entry in parsed.entries:
        url = entry.get("link") or entry.get("id")
        title = clean_text(entry.get("title"))
        if not url or not url.startswith(("http://", "https://")) or not title:
            continue
        if keep_url and not keep_url.search(url):
            continue
        summary = clean_text(entry.get("summary") or entry.get("description"), SUMMARY_MAX_CHARS)
        if keep_text and not keep_text.search(fold(f"{title} {summary or ''}")):
            continue
        if summary and summary.rstrip(" …") == title:
            summary = None
        published = _entry_date(entry)
        # Une date dans le futur (fuseau mal déclaré, date d'événement…) est ramenée à maintenant.
        published_at = to_iso(min(published, now)) if published else collected_at
        articles.append(
            Article(
                id=article_id(url),
                url=url.strip(),
                title=title,
                summary=summary,
                published_at=published_at,
                collected_at=collected_at,
                source_id=feed.source_id,
                kind=feed.kind,
                origin="feed",
                themes=assign_themes(feed.themes, title, summary, themes),
                feed_ids=[feed.id],
            )
        )
    return clean_text(parsed.feed.get("title")), articles, None


def fetch_feed(feed: Feed, themes: tuple[Theme, ...], collected_at: str,
               etag: str | None = None, last_modified: str | None = None,
               session: requests.Session | None = None) -> FetchResult:
    http = session or requests.Session()
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5",
    }
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    try:
        resp = http.get(feed.url, headers=headers, timeout=TIMEOUT)
    except requests.RequestException as exc:
        return FetchResult(feed.id, ok=False, error=f"{type(exc).__name__}: {exc}"[:300])

    result = FetchResult(
        feed.id,
        ok=False,
        http_status=resp.status_code,
        etag=resp.headers.get("ETag"),
        last_modified=resp.headers.get("Last-Modified"),
    )
    if resp.status_code == 304:
        result.ok = result.not_modified = True
        result.etag, result.last_modified = etag, last_modified
        return result
    if resp.status_code >= 400:
        result.error = f"HTTP {resp.status_code}"
        return result

    title, articles, error = parse_feed(resp.content, feed, themes, collected_at, resp.url)
    if error:
        result.error = error
        return result
    result.ok = True
    result.feed_title = title
    result.articles = articles
    return result
