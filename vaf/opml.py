"""Export OPML des flux, rangés par thème, pour un lecteur RSS (Feedly, Inoreader, NetNewsWire…).

    python -m vaf.opml                 # écrit feeds.opml à la racine du dépôt
    python -m vaf.opml -o _site/vaf.opml

Chaque flux est rangé dans le dossier de son premier thème.
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from . import config as cfg


def build_opml(conf: cfg.Config) -> str:
    root = ET.Element("opml", version="2.0")
    head = ET.SubElement(root, "head")
    ET.SubElement(head, "title").text = "VAF · Veille administrative française"
    body = ET.SubElement(root, "body")

    for theme in conf.themes:
        feeds = [f for f in conf.feeds() if f.themes and f.themes[0] == theme.id]
        if not feeds:
            continue
        folder = ET.SubElement(body, "outline", text=theme.label, title=theme.label)
        for f in feeds:
            source = conf.source(f.source_id)
            ET.SubElement(folder, "outline", type="rss", text=f.title, title=f.title,
                          xmlUrl=f.url, htmlUrl=source.site if source else "")
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export OPML")
    parser.add_argument("-o", "--output", default=str(cfg.ROOT / "feeds.opml"))
    args = parser.parse_args(argv)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_opml(cfg.load()), encoding="utf-8")
    print(f"OPML écrit : {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
