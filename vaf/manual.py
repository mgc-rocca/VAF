"""Liens ajoutés à la main (article, rapport, PDF).

Deux façons d'ajouter un lien :

1. éditer data/manual.yaml directement sur GitHub (même depuis le téléphone) ;
2. ouvrir une issue avec le modèle « Ajouter un lien » : la GitHub Action
   appelle ``python -m vaf.manual from-issue``, qui ajoute le lien au fichier
   et ferme l'issue.

En ligne de commande :

    python -m vaf.manual add https://exemple.gouv.fr/rapport.pdf \\
        --title "Rapport X" --themes fonction-publique --kind rapport
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from . import config as cfg
from .model import (
    SUMMARY_MAX_CHARS,
    Article,
    article_id,
    assign_themes,
    clean_text,
    fold,
    to_iso,
    utcnow_iso,
)
from .store import Store

MANUAL_SOURCE_ID = "manuel"
_NO_RESPONSE = {"_no response_", "aucune réponse", ""}


def manual_articles(entries: list[dict], conf: cfg.Config, now: str) -> list[Article]:
    out = []
    for e in entries:
        url = str(e.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            continue
        added = e.get("added_at") or now
        if not isinstance(added, str):  # YAML lit les dates sans guillemets comme des dates
            added = to_iso(added) if hasattr(added, "tzinfo") else f"{added}T00:00:00+00:00"
        title = clean_text(e.get("title")) or url
        summary = clean_text(e.get("note"), SUMMARY_MAX_CHARS)
        out.append(
            Article(
                id=article_id(url),
                url=url,
                title=title,
                summary=summary,
                published_at=added,
                collected_at=added,
                source_id=MANUAL_SOURCE_ID,
                kind=e.get("kind") or "lien",
                origin="manual",
                themes=assign_themes(e.get("themes") or [], title, summary, conf.themes),
                feed_ids=[],
            )
        )
    return out


def resolve_themes(values: list[str], conf: cfg.Config) -> list[str]:
    """Accepte des ids (« fonction-publique ») ou des libellés (« Fonction publique »)."""
    by_key = {}
    for t in conf.themes:
        by_key[fold(t.id)] = t.id
        by_key[fold(t.label)] = t.id
    out = []
    for v in values:
        key = fold(v.strip())
        if key in by_key and by_key[key] not in out:
            out.append(by_key[key])
    return out


def resolve_kind(value: str | None) -> str:
    if not value:
        return "lien"
    key = fold(value.strip())
    for kind_id, label in cfg.KINDS.items():
        if key in (kind_id, fold(label)):
            return kind_id
    return "lien"


def parse_issue_form(body: str) -> dict[str, str]:
    """Découpe le corps d'une issue créée avec un formulaire (« ### Champ » puis valeur)."""
    fields: dict[str, str] = {}
    for block in re.split(r"^###\s+", body or "", flags=re.M)[1:]:
        label, _, value = block.partition("\n")
        value = value.strip()
        fields[fold(label.strip())] = "" if fold(value) in _NO_RESPONSE else value
    return fields


def entry_from_issue(issue: dict, conf: cfg.Config) -> dict:
    fields = parse_issue_form(issue.get("body") or "")
    url_match = re.search(r"https?://\S+", fields.get("lien", "") or issue.get("title", ""))
    if not url_match:
        raise ValueError("Aucune adresse http(s) trouvée dans le champ « Lien ».")
    entry = {
        "url": url_match.group(0).rstrip(").,>"),
        "title": fields.get("titre") or None,
        "themes": resolve_themes(re.split(r",\s*", fields.get("themes", "")), conf),
        "kind": resolve_kind(fields.get("nature")),
        "note": fields.get("note") or None,
        "added_at": utcnow_iso(),
        "issue": issue.get("number"),
    }
    return {k: v for k, v in entry.items() if v not in (None, [], "")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ajouter un lien à la veille")
    sub = parser.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="ajouter un lien")
    add.add_argument("url")
    add.add_argument("--title")
    add.add_argument("--themes", default="", help="ids séparés par des virgules")
    add.add_argument("--kind", default="lien")
    add.add_argument("--note")
    sub.add_parser("from-issue", help="lire l'issue de l'événement GitHub ($GITHUB_EVENT_PATH)")
    args = parser.parse_args(argv)

    conf = cfg.load()
    store = Store()
    if args.cmd == "add":
        entry = {
            "url": args.url,
            "title": args.title,
            "themes": resolve_themes(args.themes.split(","), conf) if args.themes else None,
            "kind": resolve_kind(args.kind),
            "note": args.note,
            "added_at": utcnow_iso(),
        }
        entry = {k: v for k, v in entry.items() if v not in (None, [], "")}
    else:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            entry = entry_from_issue(json.load(fh)["issue"], conf)

    known = {article_id(e.get("url", "")) for e in store.load_manual()}
    if article_id(entry["url"]) in known:
        print(f"Déjà présent : {entry['url']}")
        return 0
    store.append_manual(entry)
    print(f"Ajouté : {entry['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
