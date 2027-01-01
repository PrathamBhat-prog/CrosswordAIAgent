"""News loading from local JSON bundles or public RSS feeds."""

import datetime as dt
import json
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

FEEDS = {
    "current_affairs": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "sports": "https://feeds.bbci.co.uk/sport/rss.xml",
    "entertainment": "https://www.theguardian.com/culture/rss",
}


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
                grouped.setdefault(day, []).append({
                    "title": title, "url": link, "published_date": day,
                    # RSS descriptions are snippets, not full article access.
                    "topic": topic, "summary": summary[:4000],
                })
    return grouped

