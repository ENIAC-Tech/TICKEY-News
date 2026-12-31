"""Horizon Google News + RSS scrapers adapted for TICKEY's edition/topic matrix.

Derived from Thysrael/Horizon src/scrapers/{google_news,rss}.py v2.1.0.
Use stdlib RSS 2.0 parsing and bounded downloads. Never follow links in articles.
"""
import hashlib
import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlsplit, quote
from urllib.request import Request, urlopen

from deduplication import deduplication_url_key
from photos import attach_photo

CATEGORIES = ("general", "world", "nation", "business", "technology",
              "entertainment", "sports", "science", "health", "ai")
EDITIONS = {"US": "en", "TW": "zh-Hant", "HK": "zh-Hant", "CN": "zh-Hans"}
LIMIT = 20
BBC = ("news", "news/world", "news/world/us_and_canada", "news/business",
       "news/technology", "news/entertainment_and_arts", "sport", "news/science_and_environment",
       "news/health")
YAHOO = {
    "TW": ("", None, "/politics", "/finance", "/technology",
           "/entertainment", "/sports", None, "/health"),
    "HK": ("", "/world", "/hong-kong", "/business", None, "/entertainment",
           "/sports", None, "/health"),
}
AI_TERMS = re.compile(r"人工智[能慧]|生成式|大[語语]言模型|(?<![a-z])ai(?![a-z])|artificial intelligence|"
                      r"openai|deepseek|chatgpt|anthropic|claude|gemini|machine learning|llms?\b", re.I)


def feeds(country, category):
    language = EDITIONS[country]
    endpoint = "https://news.google.com/rss"
    locale = "zh-CN" if country == "CN" else f"{language}-{country}"
    if country == "CN":
        if category in {"technology", "ai"}:
            yield "https://www.ithome.com/rss/", "IT之家"
            yield "https://www.solidot.org/index.rss", "Solidot"
        elif category == "general":
            yield "https://www.chinanews.com.cn/rss/scroll-news.xml", "中国新闻网"
    if category == "ai":
        query = '"artificial intelligence" OR "AI" OR "OpenAI" OR "DeepSeek"'
        if country != "US":
            query += ' OR "人工智慧" OR "人工智能"'
        yield f"{endpoint}/search?q={quote(query+' when:3d')}&hl={locale}&gl={country}&ceid={country}:{language}", ""
        if country == "CN":
            return
        yield {"US": ("https://techcrunch.com/category/artificial-intelligence/feed/", "TechCrunch"),
               "TW": ("https://www.ithome.com.tw/rss", "iThome"),
               "HK": ("https://unwire.hk/feed/", "unwire.hk")}[country]
        yield {"US": ("https://www.theguardian.com/technology/artificialintelligenceai/rss", "The Guardian"),
               "TW": ("https://tw.news.yahoo.com/rss/technology", "Yahoo 新聞"),
               "HK": ("https://hk.news.yahoo.com/rss", "Yahoo 新聞")}[country]
        return
    if category != "general":
        endpoint += "/headlines/section/topic/" + category.upper()
    yield f"{endpoint}?hl={locale}&gl={country}&ceid={country}:{language}", ""
    i = CATEGORIES.index(category)
    if country == "CN":
        return
    if country == "US":
        yield f"https://feeds.bbci.co.uk/{BBC[i]}/rss.xml", "BBC"
    elif YAHOO[country][i] is not None:
        yield f"https://{country.lower()}.news.yahoo.com/rss{YAHOO[country][i]}", "Yahoo 新聞"
    elif country == "HK" and category == "technology":
        yield "https://unwire.hk/feed/", "unwire.hk"
    elif country == "TW" and category == "world":
        yield "https://news.ltn.com.tw/rss/world.xml", "自由時報"


def clean(value):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", value or "")).split())


def parse_date(entry):
    for field in ("pubDate", "published", "updated", "created"):
        value = entry.findtext(field)
        if not value:
            continue
        for parse in (parsedate_to_datetime, datetime.fromisoformat):
            try:
                moment = parse(value)
                return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)
            except (ValueError, TypeError, OverflowError):
                continue
    return None


def entry_to_item(entry, publisher):
    title = clean(entry.findtext("title"))
    link = (entry.findtext("link") or "").strip()
    published = parse_date(entry)
    source = clean(entry.findtext("source")) or publisher
    if not source or not published or not link or len(link) > 2048:
        return None
    parts = urlsplit(link)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None:
        return None
    title = title.removesuffix(" - " + source).strip()
    if not title:
        return None
    key = repr(deduplication_url_key(link))
    result = dict(id=hashlib.sha256(key.encode()).hexdigest()[:20],
                headline=title[:300], url=link, source=source[:100],
                published=published.isoformat(), excerpt=clean(entry.findtext("description"))[:460])

    if publisher == "IT之家" and parts.netloc == "www.ithome.com":
        photo = re.search(r'<img\b[^>]*\bsrc="(https://img\.ithome\.com/newsuploadfiles/[^"?]+)"?', entry.findtext("description") or "")
        if photo and len(photo[1]) <= 2048:
            result["_rss_photo"] = photo[1]
    return result


def parse_feed(raw, publisher, now):
    if len(raw) > 2_000_000 or b"<!ENTITY" in raw.upper():
        raise ValueError("invalid RSS")
    result = []
    for entry in ET.fromstring(raw).findall("./channel/item")[:120]:
        try:
            row = entry_to_item(entry, publisher)
            if row and now - timedelta(hours=72) <= datetime.fromisoformat(row["published"]) <= now:
                result.append(row)
        except (TypeError, ValueError, OverflowError):
            continue
    return result


def select(rows):
    result, ids, titles = [], set(), set()
    def priority(row):
        # Reserve one slot for an illustrated lead, then keep chronological order.
        return row["published"], bool(row.get("image"))
    ordered = sorted(rows, key=priority, reverse=True)
    hero = next((r for r in ordered if r.get("jpeg")), None)
    if hero:
        ordered.insert(0, hero)
    for row in ordered:
        title = re.sub(r"\W+", "", row["headline"].casefold())
        if not title or title in titles or row["id"] in ids:
            continue
        ids.add(row["id"])
        titles.add(title)
        result.append(row)
        if len(result) == LIMIT:
            break
    return result


def fetch(country, category, now):
    result = []
    for url, publisher in feeds(country, category):
        for attempt in range(2):
            try:
                request = Request(url, headers={"User-Agent": "TICKEY-Horizon/1.0 RSS reader"})
                with urlopen(request, timeout=15) as response:
                    rows = parse_feed(response.read(2_000_001), publisher, now)
                    if category == "ai":
                        rows = [r for r in rows if AI_TERMS.search(r["headline"])]
                    result.extend(rows)
                break
            except Exception as exc:
                print(country, category, urlsplit(url).hostname, type(exc).__name__, getattr(exc, "code", ""))
                if not attempt:
                    time.sleep(8)
    result.sort(key=lambda r: r["published"], reverse=True)
    attach_photo(result)
    for row in result:
        row.pop("_rss_photo", None)
    return select(result)
