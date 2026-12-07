"""Collecte : interroge les flux, normalise et met à jour data/.

    python -m vaf.collect             # collecte tous les flux actifs
    python -m vaf.collect --dry-run   # n'écrit rien
    python -m vaf.collect --feed dgafp-actualites

Ce module n'a aucune dépendance vers le rendu : en V1, il pourra écrire dans
Supabase au lieu de data/ sans toucher au site.
"""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import requests

from . import config as cfg
from .fetch import FetchResult, fetch_feed
from .manual import manual_articles
from .model import Article, utcnow_iso
from .store import Store


def merge_into(articles: dict[str, Article], new: list[Article], take_source: bool = False) -> int:
    added = 0
    for art in new:
        existing = articles.get(art.id)
        if existing:
            existing.merge(art, take_source)
        else:
            articles[art.id] = art
            added += 1
    return added


def update_status(status: dict, result: FetchResult, feed: cfg.Feed, added: int,
                  articles: dict[str, Article], now: str) -> None:
    st = status.setdefault(feed.id, {})
    st["url"] = feed.url
    st["last_checked_at"] = now
    st["http_status"] = result.http_status
    if result.ok:
        st["last_ok_at"] = now
        st["consecutive_failures"] = 0
        st["error"] = None
        st["etag"] = result.etag
        st["last_modified"] = result.last_modified
        if not result.not_modified:
            st["entries_in_feed"] = len(result.articles)
            st["feed_title"] = result.feed_title
        st["new_last_run"] = added
    else:
        st["consecutive_failures"] = st.get("consecutive_failures", 0) + 1
        st["error"] = result.error
        st["new_last_run"] = 0
    dates = [a.published_at for a in articles.values() if feed.id in a.feed_ids]
    st["last_entry_at"] = max(dates) if dates else None


def run(feed_ids: list[str] | None = None, dry_run: bool = False) -> int:
    conf = cfg.load()
    store = Store()
    articles = store.load_articles()
    status = store.load_status()
    now = utcnow_iso()

    feeds = [f for f in conf.feeds() if not feed_ids or f.id in feed_ids]
    session = requests.Session()

    def job(feed: cfg.Feed) -> tuple[cfg.Feed, FetchResult]:
        prev = status.get(feed.id, {})
        return feed, fetch_feed(feed, conf.themes, now, prev.get("etag"),
                                prev.get("last_modified"), session)

    lines = []
    failures = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for feed, result in pool.map(job, feeds):
            added = merge_into(articles, result.articles, take_source=feed.filtered)
            update_status(status, result, feed, added, articles, now)
            if result.ok:
                state = "inchangé (304)" if result.not_modified else f"{len(result.articles)} entrées, {added} nouvelles"
                lines.append(f"| ✅ | `{feed.id}` | {state} |")
            else:
                failures += 1
                lines.append(f"| ❌ | `{feed.id}` | {result.error} |")

    manual_added = merge_into(articles, manual_articles(store.load_manual(), conf, now))

    report = [
        f"## Collecte du {now}",
        "",
        f"{len(feeds) - failures}/{len(feeds)} flux lus, {failures} en échec, "
        f"{manual_added} lien(s) manuel(s) nouveaux, {len(articles)} articles en tout.",
        "",
        "| | Flux | Résultat |",
        "|---|---|---|",
        *lines,
    ]
    print("\n".join(report))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(report) + "\n")

    if not dry_run:
        store.save_articles(articles)
        store.save_status(status)
    # La collecte ne « casse » que si aucun flux ne répond (problème réseau probable).
    return 1 if feeds and failures == len(feeds) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--feed", action="append", help="ne collecter que ce flux (répétable)")
    parser.add_argument("--dry-run", action="store_true", help="ne rien écrire dans data/")
    args = parser.parse_args(argv)
    return run(args.feed, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
