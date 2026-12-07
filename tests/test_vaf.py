from pathlib import Path

import yaml

from vaf import config as cfg
from vaf.collect import merge_into
from vaf.fetch import parse_feed
from vaf.manual import entry_from_issue, manual_articles
from vaf.model import Article, article_id, canonical_url, clean_text, keyword_themes
from vaf.opml import build_opml
from vaf.store import Store

FIXTURES = Path(__file__).parent / "fixtures"
CONF = cfg.load()
FEED = cfg.Feed(id="test", title="Test", url="https://exemple.gouv.fr/rss", source_id="test",
                source_name="Test", themes=("general",), kind="actualite")
NOW = "2026-12-07T10:00:00+00:00"


def test_config_is_valid():
    assert CONF.feeds(), "au moins un flux actif"
    for feed in CONF.feeds(enabled_only=False):
        assert feed.url.startswith("https://")


def test_canonical_url_strips_tracking_and_fragment():
    assert canonical_url("http://Exemple.gouv.fr/a/?utm_source=x&id=3#top") == "https://exemple.gouv.fr/a?id=3"
    assert article_id("https://exemple.gouv.fr/a?utm_medium=rss") == article_id("https://exemple.gouv.fr/a/")


def test_clean_text_strips_html_and_truncates():
    assert clean_text("<p>Bonjour&nbsp;<b>Martin</b></p>") == "Bonjour Martin"
    assert clean_text("mot " * 200, 50).endswith(" …")
    assert clean_text("  ") is None


def test_keyword_themes_ignore_accents_and_word_boundaries():
    assert "finances-publiques" in keyword_themes("La DETTE publique explose", CONF.themes)
    assert "finances-publiques" not in keyword_themes("Les plfoo", CONF.themes)


def test_parse_feed_normalizes_entries():
    title, articles, error = parse_feed((FIXTURES / "sample.rss").read_bytes(), FEED, CONF.themes, NOW)
    assert error is None and title == "Flux de test"
    assert len(articles) == 2  # l'entrée sans lien est ignorée
    first = articles[0]
    assert first.published_at == "2026-12-04T08:30:00+00:00"
    assert first.summary == "Le rapport de la DGAFP dresse un bilan des effectifs."
    assert first.themes == ["fonction-publique"]  # « general » retiré quand un thème précis existe
    assert articles[1].themes == ["finances-publiques"]
    assert set(first.to_dict()) == {"id", "url", "title", "summary", "published_at", "collected_at",
                                    "source_id", "kind", "origin", "themes", "feed_ids"}


def test_merge_deduplicates_and_unions(tmp_path):
    _, articles, _ = parse_feed((FIXTURES / "sample.rss").read_bytes(), FEED, CONF.themes, NOW)
    other = Article.from_dict({**articles[0].to_dict(), "themes": ["institutions"], "feed_ids": ["autre"]})
    store = {}
    assert merge_into(store, articles) == 2
    assert merge_into(store, [other]) == 0
    merged = store[articles[0].id]
    assert merged.feed_ids == ["autre", "test"]
    assert merged.themes == ["fonction-publique", "institutions"]

    s = Store(tmp_path)
    s.save_articles(store)
    assert (tmp_path / "articles" / "2026-12.json").exists()
    assert s.load_articles().keys() == store.keys()
    assert s.save_articles(store) == []  # rien ne change, rien n'est réécrit


def test_manual_links_from_issue_and_file(tmp_path):
    body = ("### Lien\n\nhttps://exemple.gouv.fr/rapport.pdf\n\n### Titre\n\n_No response_\n\n"
            "### Thèmes\n\nFonction publique, Finances publiques\n\n### Nature\n\nRapport\n\n"
            "### Note\n\nÀ lire avant l'oral")
    entry = entry_from_issue({"number": 7, "title": "Ajout", "body": body}, CONF)
    assert entry["url"] == "https://exemple.gouv.fr/rapport.pdf"
    assert entry["themes"] == ["fonction-publique", "finances-publiques"]
    assert entry["kind"] == "rapport" and "title" not in entry

    s = Store(tmp_path)
    s.manual_path.write_text("# commentaire\nlinks: []\n", encoding="utf-8")
    s.append_manual(entry)
    s.append_manual({"url": "https://exemple.gouv.fr/b", "added_at": "2026-12-01T00:00:00+00:00"})
    text = s.manual_path.read_text(encoding="utf-8")
    assert text.startswith("# commentaire")
    links = yaml.safe_load(text)["links"]
    assert len(links) == 2

    arts = manual_articles(links, CONF, NOW)
    assert arts[0].origin == "manual" and arts[0].title == "https://exemple.gouv.fr/rapport.pdf"
    assert arts[1].themes == ["general"]


def test_opml_groups_by_theme():
    opml = build_opml(CONF)
    assert opml.count('type="rss"') == len(CONF.feeds())
    assert "Fonction publique" in opml


def test_render_builds_site(tmp_path):
    from vaf.render import build

    _, articles, _ = parse_feed((FIXTURES / "sample.rss").read_bytes(), FEED, CONF.themes, NOW)
    s = Store(tmp_path / "data")
    s.save_articles({a.id: a for a in articles})
    s.save_status({"vie-publique-actualites": {"consecutive_failures": 2, "error": "HTTP 403"}})
    out = tmp_path / "_site"
    build(out, s)
    assert (out / "index.html").exists()
    archive = (out / "archives" / "2026-12.html").read_text(encoding="utf-8")
    assert "Rapport annuel" in archive
    assert '<option value="test">test (2)</option>' in archive  # filtre par source
    assert 'data-source="test"' in archive
    assert "HTTP 403" in (out / "sources.html").read_text(encoding="utf-8")
    assert (out / "vaf.opml").exists() and (out / "data" / "articles.json").exists()


def test_url_pattern_keeps_only_matching_entries():
    feed = cfg.Feed(id="t", title="T", url="https://exemple.gouv.fr/rss", source_id="t", source_name="T",
                    themes=("general",), kind="rapport", url_pattern=r"/a$")
    rss = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>'
           b'<item><title>Gard\xc3\xa9</title><link>https://exemple.gouv.fr/a</link></item>'
           b'<item><title>Ecart\xc3\xa9</title><link>https://exemple.gouv.fr/b</link></item>'
           b'</channel></rss>')
    _, articles, _ = parse_feed(rss, feed, CONF.themes, NOW)
    assert [a.url for a in articles] == ["https://exemple.gouv.fr/a"]


def test_senat_keeps_only_information_reports():
    feed = next(f for f in CONF.feeds() if f.id == "senat-rapports")
    keep = __import__("re").compile(feed.url_pattern)
    assert keep.search("http://www.senat.fr/notice-rapport/2026/r26-149-notice.html")
    assert keep.search("https://www.senat.fr/rap/r25-851/r25-851.html")
    assert not keep.search("http://www.senat.fr/rap/l26-219/l26-219.html")
    assert not keep.search("http://www.senat.fr/rap/a26-158-6/a26-158-6.html")


def test_text_pattern_and_source_attribution():
    vp = next(f for f in CONF.feeds() if f.id == "vie-publique-rapports")
    hcfp = next(f for f in CONF.feeds() if f.id == "hcfp-vie-publique-rapports")
    rss = ('<?xml version="1.0"?><rss version="2.0"><channel><title>VP</title>'
           '<item><title>Avis sur le PLF 2027</title><link>https://www.vie-publique.fr/rapport/1</link>'
           '<description>Le Haut Conseil des finances publiques estime que…</description></item>'
           '<item><title>Autre rapport</title><link>https://www.vie-publique.fr/rapport/2</link></item>'
           '</channel></rss>').encode()
    _, general, _ = parse_feed(rss, vp, CONF.themes, NOW)
    _, specific, _ = parse_feed(rss, hcfp, CONF.themes, NOW)
    assert [a.url for a in specific] == ["https://www.vie-publique.fr/rapport/1"]
    store = {}
    merge_into(store, general, take_source=vp.filtered)
    merge_into(store, specific, take_source=hcfp.filtered)
    art = store[specific[0].id]
    assert art.source_id == "hcfp" and set(art.feed_ids) == {vp.id, hcfp.id}
    assert store[general[1].id].source_id == "vie-publique"


def test_inspections_pattern_matches_vie_publique_wording():
    feed = next(f for f in CONF.feeds() if f.id == "inspections-vie-publique-rapports")
    import re
    from vaf.model import fold
    keep = re.compile(feed.text_pattern)
    assert keep.search(fold("L'Inspection générale des affaires sociales (IGAS) publie son rapport"))
    assert not keep.search(fold("Le Comité consultatif du secteur financier"))
