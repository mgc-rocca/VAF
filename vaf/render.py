"""Rendu du site statique à partir de data/ et config/ (aucun accès réseau).

    python -m vaf.render              # écrit _site/
    python -m vaf.render -o autre_dossier
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config as cfg
from .manual import MANUAL_SOURCE_ID
from .model import Article
from .opml import build_opml
from .store import Store

PARIS = ZoneInfo("Europe/Paris")
RECENT_DAYS = 60
# Un flux sans nouvel article depuis ce délai est signalé (les rapports sont plus rares).
STALE_DAYS = 90
STALE_DAYS_REPORTS = 400
REPORT_KINDS = {"rapport", "etude"}

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(PARIS)


def day_label(d) -> str:
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"


def month_label(key: str) -> str:
    year, month = key.split("-")
    return f"{MOIS[int(month) - 1].capitalize()} {year}"


def group_by_day(articles: list[Article]) -> list[tuple[str, list[Article]]]:
    ordered = sorted(articles, key=lambda a: a.published_at, reverse=True)
    return [(day_label(day), list(items))
            for day, items in groupby(ordered, key=lambda a: _local(a.published_at).date())]


def sources_in(articles: list[Article], names: dict[str, str]) -> list[tuple[str, str, int]]:
    """Sources présentes dans la liste, pour le filtre : (id, nom, nombre d'articles)."""
    counts: dict[str, int] = {}
    for a in articles:
        counts[a.source_id] = counts.get(a.source_id, 0) + 1
    return sorted(((sid, names.get(sid, sid), n) for sid, n in counts.items()), key=lambda x: x[1].lower())


def feed_health(conf: cfg.Config, status: dict, now: datetime) -> list[dict]:
    rows = []
    for source in conf.sources:
        for feed in source.feeds:
            st = status.get(feed.id, {})
            stale = STALE_DAYS_REPORTS if feed.kind in REPORT_KINDS else STALE_DAYS
            problem = None
            if not feed.enabled:
                problem = "désactivé"
            elif not st:
                problem = "pas encore collecté"
            elif st.get("consecutive_failures"):
                problem = f"en échec ({st.get('error')}) depuis {st['consecutive_failures']} collecte(s)"
            elif st.get("last_entry_at") and now - datetime.fromisoformat(st["last_entry_at"]) > timedelta(days=stale):
                problem = f"aucun nouvel article depuis plus de {stale} jours"
            elif not st.get("last_entry_at"):
                problem = "aucun article reçu"
            rows.append({"source": source, "feed": feed, "status": st, "problem": problem})
    return rows


def build(output: Path, store: Store | None = None) -> None:
    conf = cfg.load()
    store = store or Store()
    articles = list(store.load_articles().values())
    status = store.load_status()
    now = datetime.now(timezone.utc)

    source_names = {s.id: s.name for s in conf.sources}
    source_names[MANUAL_SOURCE_ID] = "Ajout manuel"

    env = Environment(loader=FileSystemLoader(cfg.ROOT / "templates"),
                      autoescape=select_autoescape(["html", "j2"]))
    env.filters["heure"] = lambda iso: _local(iso).strftime("%H:%M")
    env.filters["date_courte"] = lambda iso: _local(iso).strftime("%d/%m/%Y") if iso else "—"
    common = {
        "conf": conf,
        "themes": [t for t in conf.themes],
        "kinds": cfg.KINDS,
        "source_names": source_names,
        "report_kinds": REPORT_KINDS,
        "generated_at": now.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M"),
        "month_label": month_label,
    }

    if output.exists():
        shutil.rmtree(output)
    (output / "archives").mkdir(parents=True)

    months = sorted({a.published_at[:7] for a in articles}, reverse=True)
    recent = [a for a in articles if now - datetime.fromisoformat(a.published_at) <= timedelta(days=RECENT_DAYS)]
    health = feed_health(conf, status, now)
    problems = [h for h in health if h["problem"] and h["feed"].enabled]

    def write(path: str, template: str, **ctx) -> None:
        depth = path.count("/")
        html = env.get_template(template).render(**common, root="../" * depth, **ctx)
        (output / path).write_text(html, encoding="utf-8")

    write("index.html", "list.html.j2", title="Actualités", page="index",
          days=group_by_day(recent), months=months, problems=problems,
          sources=sources_in(recent, source_names),
          intro=f"Les {RECENT_DAYS} derniers jours, {len(recent)} articles.")
    for m in months:
        items = [a for a in articles if a.published_at.startswith(m)]
        write(f"archives/{m}.html", "list.html.j2", title=month_label(m), page="archives",
              days=group_by_day(items), months=months, problems=[],
              sources=sources_in(items, source_names),
              intro=f"{len(items)} articles.")
    write("archives/index.html", "archives.html.j2", title="Archives", page="archives",
          months=[(m, sum(a.published_at.startswith(m) for a in articles)) for m in months])
    write("sources.html", "sources.html.j2", title="Sources", page="sources", health=health)

    (output / "data").mkdir()
    ordered = sorted(articles, key=lambda a: a.published_at, reverse=True)
    (output / "data" / "articles.json").write_text(
        json.dumps([a.to_dict() for a in ordered], ensure_ascii=False), encoding="utf-8")
    (output / "vaf.opml").write_text(build_opml(conf), encoding="utf-8")
    (output / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Site écrit dans {output} : {len(articles)} articles, {len(months)} mois, "
          f"{len(problems)} flux à surveiller.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rendu du site statique")
    parser.add_argument("-o", "--output", default=str(cfg.ROOT / "_site"))
    args = parser.parse_args(argv)
    build(Path(args.output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
