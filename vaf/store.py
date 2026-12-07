"""Stockage des articles dans le dépôt (data/).

- data/articles/AAAA-MM.json : articles du mois (date de publication), triés
  du plus récent au plus ancien. Un fichier par mois garde des diffs lisibles
  et s'importe tel quel dans une table Postgres.
- data/status.json : état de chaque flux (dernier succès, dernière erreur…).
- data/manual.yaml : liens ajoutés à la main (source de vérité, éditable).
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from .config import ROOT
from .model import Article

DATA_DIR = ROOT / "data"


class Store:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = data_dir
        self.articles_dir = data_dir / "articles"
        self.status_path = data_dir / "status.json"
        self.manual_path = data_dir / "manual.yaml"

    # Articles -------------------------------------------------------------

    def load_articles(self) -> dict[str, Article]:
        articles: dict[str, Article] = {}
        if not self.articles_dir.exists():
            return articles
        for path in sorted(self.articles_dir.glob("*.json")):
            for raw in json.loads(path.read_text(encoding="utf-8")):
                art = Article.from_dict(raw)
                articles[art.id] = art
        return articles

    def save_articles(self, articles: dict[str, Article]) -> list[Path]:
        by_month: dict[str, list[Article]] = {}
        for art in articles.values():
            by_month.setdefault(art.published_at[:7], []).append(art)

        self.articles_dir.mkdir(parents=True, exist_ok=True)
        written = []
        for month, items in by_month.items():
            items.sort(key=lambda a: (a.published_at, a.id), reverse=True)
            path = self.articles_dir / f"{month}.json"
            content = json.dumps([a.to_dict() for a in items], ensure_ascii=False, indent=1) + "\n"
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                path.write_text(content, encoding="utf-8")
                written.append(path)
        return written

    # État des flux --------------------------------------------------------

    def load_status(self) -> dict[str, dict]:
        if not self.status_path.exists():
            return {}
        return json.loads(self.status_path.read_text(encoding="utf-8"))

    def save_status(self, status: dict[str, dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.status_path.write_text(
            json.dumps(dict(sorted(status.items())), ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )

    # Liens ajoutés à la main ---------------------------------------------

    def load_manual(self) -> list[dict]:
        if not self.manual_path.exists():
            return []
        data = yaml.safe_load(self.manual_path.read_text(encoding="utf-8")) or {}
        return data.get("links") or []

    def append_manual(self, entry: dict) -> None:
        """Ajoute un lien à data/manual.yaml en gardant les commentaires du fichier."""
        block = yaml.safe_dump([entry], allow_unicode=True, sort_keys=False, width=1000)
        block = "".join("  " + line if line.strip() else line for line in block.splitlines(True))
        text = self.manual_path.read_text(encoding="utf-8") if self.manual_path.exists() else ""
        if "links: []" in text:
            text = text.replace("links: []", "links:")
        elif "links:" not in text:
            text += "links:\n"
        if not text.endswith("\n"):
            text += "\n"
        self.manual_path.write_text(text + block, encoding="utf-8")
