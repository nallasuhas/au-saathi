"""Discover authorised URLs from robots.txt and the sitemaps."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.robotparser import RobotFileParser

_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


@dataclass
class SitemapEntry:
    url: str
    lastmod: str | None
    source: str  # which sitemap listed it


def parse_robots(text: str, robots_url: str) -> tuple[RobotFileParser, list[str]]:
    rp = RobotFileParser()
    rp.set_url(robots_url)
    rp.parse(text.splitlines())
    sitemaps = [
        line.split(":", 1)[1].strip()
        for line in text.splitlines()
        if line.lower().startswith("sitemap:")
    ]
    return rp, sitemaps


def parse_sitemap(xml_text: str | bytes) -> tuple[list[str], list[tuple[str, str | None]]]:
    """Return (child sitemap URLs, [(page URL, lastmod)]) from one sitemap document."""
    if isinstance(xml_text, str):
        xml_text = xml_text.encode("utf-8")
    root = ET.fromstring(xml_text)
    tag = root.tag.split("}")[-1]
    children: list[str] = []
    pages: list[tuple[str, str | None]] = []
    if tag == "sitemapindex":
        for loc in root.findall("sm:sitemap/sm:loc", _NS):
            if loc.text:
                children.append(loc.text.strip())
    else:
        for node in root.findall("sm:url", _NS):
            loc = node.find("sm:loc", _NS)
            lastmod = node.find("sm:lastmod", _NS)
            if loc is not None and loc.text:
                pages.append((loc.text.strip(), lastmod.text.strip() if lastmod is not None and lastmod.text else None))
    return children, pages
