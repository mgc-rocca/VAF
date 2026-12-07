"""Vérifie que chaque flux de config/sources.yaml répond et contient des entrées.

    python -m vaf.check_feeds            # tableau Markdown, code 0
    python -m vaf.check_feeds --strict   # code 1 si un flux actif est en échec

N'écrit rien dans data/.
"""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from . import config as cfg
from .fetch import fetch_feed
from .model import utcnow_iso


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--all", action="store_true", help="inclure les flux désactivés")
    args = parser.parse_args(argv)

    conf = cfg.load()
    feeds = conf.feeds(enabled_only=not args.all)
    now = utcnow_iso()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda f: (f, fetch_feed(f, conf.themes, now)), feeds))

    lines = ["| | Flux | HTTP | Entrées | Plus récente | Détail |", "|---|---|---|---|---|---|"]
    failed = 0
    for feed, res in results:
        latest = max((a.published_at for a in res.articles), default="")[:10]
        ok = res.ok and res.articles
        if not ok:
            failed += 1
        detail = res.error or ("aucune entrée" if res.ok and not res.articles else res.feed_title or "")
        lines.append(
            f"| {'✅' if ok else '❌'} | `{feed.id}` | {res.http_status or '-'} | "
            f"{len(res.articles)} | {latest} | {detail} |"
        )
    report = "\n".join([f"## Vérification des flux ({now})", "",
                        f"{len(feeds) - failed}/{len(feeds)} flux OK.", "", *lines])
    print(report)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")
    return 1 if args.strict and failed else 0


if __name__ == "__main__":
    sys.exit(main())
