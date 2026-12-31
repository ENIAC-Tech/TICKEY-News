"""Read only a publisher's own article and its matching Open Graph photo."""
from difflib import SequenceMatcher
import base64
from io import BytesIO
from http.client import HTTPException
from html.parser import HTMLParser
from PIL import Image, ImageOps
import re
from urllib.parse import urlsplit, urljoin
from urllib.request import Request, HTTPRedirectHandler, build_opener


HOSTS = {
    "www.ithome.com": {"img.ithome.com"},
    "www.bbc.co.uk": {"ichef.bbci.co.uk"}, "www.bbc.com": {"ichef.bbci.co.uk"},
    "www.theguardian.com": {"i.guim.co.uk"},
    "techcrunch.com": {"techcrunch.com"},
    "www.ithome.com.tw": {"www.ithome.com.tw"},
    "unwire.hk": {"unwire.hk", "cdn.unwire.hk"},
    **{f"{region}.{channel}.yahoo.com": {"s.yimg.com", "media.zenfs.com"}
       for region in ("tw", "hk") for channel in ("news", "sports", "stock", "finance")},
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class OpenGraph(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            data = dict(attrs)
            name = data.get("property") or data.get("name")
            if name in {"og:title", "og:image"} and data.get("content"):
                self.tags.setdefault(name, data["content"])


def host(url):
    parts = urlsplit(url)
    return parts.netloc if parts.scheme == "https" else ""


def matching_photo(row, page):
    parser = OpenGraph()
    parser.feed(page)
    def key(value):
        return re.sub(r"\W", "", value.casefold())
    title = key(parser.tags.get("og:title", ""))
    if not title or SequenceMatcher(None, key(row["headline"]), title).ratio() < .74:
        return None
    image = urljoin(row["url"], parser.tags.get("og:image", ""))
    if (host(image) in HOSTS.get(host(row["url"]), ()) and len(image) <= 2048
            and not re.search(r"(default|placeholder|logo)\b", image, re.I)):
        return image


def thumbnail(raw):
    if len(raw) > 4_000_000:
        return None
    with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
        if image.width * image.height > 16_000_000 or min(image.size) < 100:
            return None
        image.thumbnail((640, 480))
        image = ImageOps.exif_transpose(image).convert("RGB")
        for quality in (82, 65, 45):
            out = BytesIO()
            image.save(out, format="JPEG", quality=quality, optimize=True)
            if out.tell() <= 48_000:
                return base64.b64encode(out.getvalue()).decode("ascii")
    return None


def attach_photo(rows):
    opener = build_opener(NoRedirect)
    headers = {"User-Agent": "TICKEY-Horizon/1.0 RSS reader"}
    direct = [r for r in rows if host(r["url"]) in HOSTS]
    for row in direct[:3]:
        try:
            image = row.get("_rss_photo")
            if not image or host(image) not in HOSTS[host(row["url"])]:
                with opener.open(Request(row["url"], headers=headers), timeout=6) as page:
                    image = matching_photo(row, page.read(512000).decode("utf-8", "replace"))
            if not image:
                continue
            with opener.open(Request(image, headers=headers), timeout=6) as media:
                preview = thumbnail(media.read(4_000_001))
                if preview:
                    row["image"] = image
                    row["jpeg"] = preview
                    return
        except (OSError, ValueError, HTTPException, Image.DecompressionBombError):
            continue
