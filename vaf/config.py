"""Lecture de config/sources.yaml et config/themes.yaml."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"

KINDS = {
    "actualite": "Actualité",
    "rapport": "Rapport",
    "etude": "Étude",
    "discours": "Discours",
    "loi": "Loi",
    "jurisprudence": "Jurisprudence",
    "concours": "Concours",
    "communique": "Communiqué",
    "lien": "Lien ajouté",
}


@dataclass(frozen=True)
class Theme:
    id: str
    label: str
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class Feed:
    id: str
    title: str
    url: str
    source_id: str
    source_name: str
    themes: tuple[str, ...]
    kind: str
    enabled: bool = True
    note: str | None = None
    # Expression régulière : seules les entrées dont l'adresse correspond sont gardées.
    url_pattern: str | None = None
    # Expression régulière cherchée dans le titre et le résumé, en minuscules et sans accents :
    # seules les entrées qui correspondent sont gardées.
    text_pattern: str | None = None

    @property
    def filtered(self) -> bool:
        return bool(self.url_pattern or self.text_pattern)


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    site: str
    priority: str
    feeds: tuple[Feed, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Config:
    themes: tuple[Theme, ...]
    sources: tuple[Source, ...]

    @property
    def theme_ids(self) -> set[str]:
        return {t.id for t in self.themes}

    def theme_label(self, theme_id: str) -> str:
        for t in self.themes:
            if t.id == theme_id:
                return t.label
        return theme_id

    def feeds(self, enabled_only: bool = True) -> list[Feed]:
        return [f for s in self.sources for f in s.feeds if f.enabled or not enabled_only]

    def source(self, source_id: str) -> Source | None:
        return next((s for s in self.sources if s.id == source_id), None)


def _read_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load(config_dir: Path = CONFIG_DIR) -> Config:
    raw_themes = _read_yaml(config_dir / "themes.yaml").get("themes", [])
    themes = tuple(
        Theme(id=t["id"], label=t["label"], keywords=tuple(t.get("keywords") or ()))
        for t in raw_themes
    )
    theme_ids = {t.id for t in themes}

    sources = []
    seen_feed_ids: set[str] = set()
    for s in _read_yaml(config_dir / "sources.yaml").get("sources", []):
        feeds = []
        for f in s.get("feeds", []):
            if f["id"] in seen_feed_ids:
                raise ValueError(f"Identifiant de flux en double : {f['id']}")
            seen_feed_ids.add(f["id"])
            unknown = set(f.get("themes", [])) - theme_ids
            if unknown:
                raise ValueError(f"Flux {f['id']} : thèmes inconnus {sorted(unknown)}")
            kind = f.get("kind", "actualite")
            if kind not in KINDS:
                raise ValueError(f"Flux {f['id']} : nature inconnue « {kind} »")
            for key in ("url_pattern", "text_pattern"):
                if f.get(key):
                    try:
                        re.compile(f[key])
                    except re.error as exc:
                        raise ValueError(f"Flux {f['id']} : {key} invalide ({exc})") from exc
            feeds.append(
                Feed(
                    id=f["id"],
                    title=f.get("title", f["id"]),
                    url=f["url"],
                    source_id=s["id"],
                    source_name=s["name"],
                    themes=tuple(f.get("themes", [])),
                    kind=kind,
                    enabled=f.get("enabled", True),
                    note=f.get("note"),
                    url_pattern=f.get("url_pattern"),
                    text_pattern=f.get("text_pattern"),
                )
            )
        sources.append(
            Source(
                id=s["id"],
                name=s["name"],
                site=s.get("site", ""),
                priority=s.get("priority", "moyenne"),
                feeds=tuple(feeds),
            )
        )
    return Config(themes=themes, sources=tuple(sources))
