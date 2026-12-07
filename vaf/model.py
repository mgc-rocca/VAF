"""L'article normalisé.

C'est le format pivot du projet : la collecte le produit, le rendu le lit,
et il correspond colonne pour colonne à la table ``articles`` prévue pour
Supabase (voir supabase/schema.sql).
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .config import Theme

SUMMARY_MAX_CHARS = 500

# Paramètres de suivi retirés des URL avant de calculer l'identifiant.
_TRACKING_PARAMS = re.compile(r"^(utm_|xtor$|at_|fbclid$|gclid$|mc_cid$|mc_eid$)")


@dataclass
class Article:
    id: str
    url: str
    title: str
    summary: str | None
    published_at: str  # ISO 8601, UTC
    collected_at: str  # ISO 8601, UTC
    source_id: str
    kind: str
    origin: str  # "feed" ou "manual"
    themes: list[str] = field(default_factory=list)
    feed_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Article":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    def merge(self, other: "Article", take_source: bool = False) -> None:
        """Fusionne un doublon (même URL vue dans un autre flux).

        take_source : l'autre flux est plus précis (flux filtré qui repère une institution
        dans un flux généraliste), l'article lui est donc attribué.
        """
        if take_source:
            self.source_id = other.source_id
        self.themes = sorted(set(self.themes) | set(other.themes))
        self.feed_ids = sorted(set(self.feed_ids) | set(other.feed_ids))
        if not self.summary and other.summary:
            self.summary = other.summary
        _drop_general_if_specific(self.themes)


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def canonical_url(url: str) -> str:
    """URL sans fragment ni paramètres de suivi, hôte en minuscules."""
    parts = urlsplit(url.strip())
    query = urlencode(
        [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
         if not _TRACKING_PARAMS.match(k)]
    )
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme
    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return urlunsplit((scheme, parts.netloc.lower(), path, query, ""))


def article_id(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()[:16]


_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")


def clean_text(value: str | None, max_chars: int | None = None) -> str | None:
    """Retire le HTML et les espaces superflus ; tronque proprement."""
    if not value:
        return None
    text = html.unescape(_TAG.sub(" ", value))
    text = _SPACES.sub(" ", text).strip()
    if not text:
        return None
    if max_chars and len(text) > max_chars:
        cut = text[:max_chars].rsplit(" ", 1)[0]
        text = cut.rstrip(" ,;:.") + " …"
    return text


def fold(text: str) -> str:
    """Minuscules sans accents, pour comparer des mots-clés."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.replace("’", "'")


def keyword_themes(text: str, themes: tuple[Theme, ...]) -> set[str]:
    folded = fold(text)
    found = set()
    for theme in themes:
        for kw in theme.keywords:
            if re.search(r"(?<!\w)" + re.escape(fold(kw)) + r"(?!\w)", folded):
                found.add(theme.id)
                break
    return found


def _drop_general_if_specific(themes: list[str]) -> None:
    if "general" in themes and len(themes) > 1:
        themes.remove("general")


def assign_themes(base: tuple[str, ...] | list[str], title: str, summary: str | None,
                  themes: tuple[Theme, ...]) -> list[str]:
    found = set(base) | keyword_themes(f"{title} {summary or ''}", themes)
    result = sorted(found) or ["general"]
    _drop_general_if_specific(result)
    return result
