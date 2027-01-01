"""News loading from local JSON bundles or public RSS feeds."""

import datetime as dt
from html.parser import HTMLParser
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

FEEDS = {
    "current_affairs": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "sports": "https://feeds.bbci.co.uk/sport/rss.xml",
    "entertainment": "https://www.theguardian.com/culture/rss",
}


class _ArticleParser(HTMLParser):
    """Collect readable paragraph text from article/main content containers."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.paragraph_depth = 0
        self.parts: list[str] = []
        self.buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"article", "main"} or attrs.get("itemprop") == "articleBody":
            self.depth += 1
        if tag == "p" and (self.depth or not self.parts):
            self.paragraph_depth += 1
            self.buffer = []

    def handle_data(self, data):
        if self.paragraph_depth:
            text = " ".join(data.split())
            if text:
                self.buffer.append(text)

    def handle_endtag(self, tag):
        if tag == "p" and self.paragraph_depth:
            paragraph = " ".join(self.buffer).strip()
            if paragraph:
                self.parts.append(paragraph)
            self.paragraph_depth -= 1
        elif tag in {"article", "main"} and self.depth:
            self.depth -= 1


def _fetch_article_text(url: str) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; NewsCrosswordEngine/0.1)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "application/xhtml+xml"}:
            raise ValueError(f"unsupported article content type: {content_type}")
        html = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
    parser = _ArticleParser()
    parser.feed(html)
    text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    if len(text) < 500:
        raise ValueError("article page did not yield at least 500 characters of body text")
    return text


def _date(value: str) -> str:
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.date().isoformat()
    except ValueError:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(value).date().isoformat()


def from_dir(directory: Path) -> dict[str, list[dict]]:
    result = {}
    for path in sorted(directory.glob("*.json")):
        items = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(items, dict):
            items = items.get("articles", [])
        for item in items:
            day = item["published_date"]
            result.setdefault(day, []).append(item)
    return result


def fetch(days_back: int = 14) -> dict[str, list[dict]]:
    today = dt.date.today()
    cutoff = today - dt.timedelta(days=days_back)
    grouped: dict[str, list[dict]] = {}
    for topic, url in FEEDS.items():
        request = urllib.request.Request(url, headers={"User-Agent": "NewsCrosswordEngine/0.1"})
        with urllib.request.urlopen(request, timeout=30) as response:
            root = ET.fromstring(response.read())
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            published = item.findtext("pubDate") or ""
            summary = (item.findtext("description") or "").strip()
            if not title or not link or not published:
                continue
            try:
                day = _date(published)
            except (ValueError, TypeError):
                continue
            parsed_day = dt.date.fromisoformat(day)
            if cutoff <= parsed_day <= today:
                try:
                    article_text = _fetch_article_text(link)
                except (OSError, ValueError, UnicodeError):
                    # Never pass a feed snippet off as article body. Failed pages
                    # are omitted so date coverage checks can fail visibly.
                    continue
                grouped.setdefault(day, []).append({
                    "title": title, "url": link, "published_date": day,
                    "topic": topic, "summary": summary[:4000], "text": article_text,
                })
    return grouped

