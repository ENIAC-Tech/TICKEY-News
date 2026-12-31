import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import build
import sources
from photos import matching_photo, thumbnail
import base64
from io import BytesIO
from PIL import Image


class NewsTest(unittest.TestCase):
    def test_china_feeds_and_photo(self):
        for category in sources.CATEGORIES:
            urls = [url for url, _ in sources.feeds("CN", category)]
            self.assertTrue(any("hl=zh-CN&gl=CN&ceid=CN:zh-Hans" in url for url in urls))
        entry = sources.ET.fromstring("""<item><title>AI 设备</title>
            <link>https://www.ithome.com/1/123.htm</link><pubDate>2026-12-31T08:00:00Z</pubDate>
            <description><![CDATA[<img src="https://img.ithome.com/newsuploadfiles/a.jpg?format=auto">]]></description></item>""")
        self.assertEqual(sources.entry_to_item(entry, "IT之家")["_rss_photo"],
                         "https://img.ithome.com/newsuploadfiles/a.jpg")
        self.assertNotIn("_rss_photo", sources.entry_to_item(entry, "Other"))

    def test_ai_edition_retains_angle_lost_in_cached_and_fresh_copy(self):
        now = datetime.now(UTC)
        row = dict(id="a", headline="測試學校開設AI課程",
                   published=now.isoformat(), excerpt="")
        copy = dict(title="測試學校開課", summary="學校開課。")
        previous = [{**row, **copy}]
        with patch.object(build, "summarize", return_value={"a": copy}) as rewrite:
            updated, ok = build.build_category("TW", "ai", now, [row], previous)
            self.assertTrue(ok)
            self.assertEqual(updated[0]["title"], row["headline"])
            self.assertEqual(build.build_category("TW", "ai", now, [row], updated), (updated, True))
            self.assertEqual(build.build_category("TW", "business", now, [row], previous), (previous, True))
            rewrite.assert_called_once()

    def test_preview_is_bounded_jpeg(self):
        stream = BytesIO()
        Image.new("RGB", (1200, 900)).save(stream, format="PNG")
        data = base64.b64decode(thumbnail(stream.getvalue()))
        self.assertLessEqual(len(data), 48000)
        with Image.open(BytesIO(data)) as preview:
            self.assertEqual(preview.format, "JPEG")
            self.assertEqual(preview.size, (640, 480))

    def test_related_photo_only(self):
        row = dict(headline="AI investment grows", url="https://tw.news.yahoo.com/a")
        page = '<meta property="og:title" content="AI investment grows"><meta property="og:image" content="https://s.yimg.com/hero.jpg">'
        self.assertEqual(matching_photo(row, page), "https://s.yimg.com/hero.jpg")
        self.assertIsNone(matching_photo(row, page.replace("AI investment grows", "Weather prediction")))
        self.assertIsNone(matching_photo(row, page.replace("s.yimg.com", "unrelated.example")))
        self.assertTrue(sources.AI_TERMS.search("新一代 AI 模型發布"))
        self.assertFalse(sources.AI_TERMS.search("Airline launches flights"))

    def test_bad_item_does_not_suppress_siblings(self):
        rows = [dict(id=str(i)) for i in range(4)]
        def answer(batch, _):
            if any(r["id"] == "2" for r in batch):
                raise ValueError()
            return {r["id"]: {"title": "News", "summary": "Update"} for r in batch}
        with patch.object(build, "generate", side_effect=answer), patch.object(build.time, "sleep"):
            self.assertEqual(set(build.summarize(rows, "English")), {"0", "1", "3"})

    def test_rss_filters_future_and_collapses_tracking_urls(self):
        now = datetime(2026, 1, 3, tzinfo=UTC)
        entries = "".join(f"""<item><title>{i} - Press</title><source>Press</source>
        <link>https://example.org/a?utm_source={i}</link>
        <pubDate>Fri, 0{i} Jan 2026 00:00:00 GMT</pubDate></item>""" for i in range(1, 5))
        raw = f"<rss><channel>{entries}<item/></channel></rss>".encode()
        rows = sources.select(sources.parse_feed(raw, "", now))
        self.assertEqual([r["headline"] for r in rows], ["3"])

    def test_rolling_twenty_reuse_and_expiry(self):
        now = datetime.now(UTC)
        rows = [dict(id=str(i), headline=str(i), published=(now - timedelta(minutes=i)).isoformat(),
                     excerpt="", source="press", url="https://example.org/"+str(i)) for i in range(28)]
        with patch.object(build, "summarize", side_effect=lambda batch, _: {
                r["id"]: dict(title=r["headline"], summary="summary") for r in batch}) as ai:
            first, ok = build.build_category("TW", "world", now, rows, [])
            self.assertTrue(ok)
            self.assertEqual(len(first), 20)
            self.assertEqual(ai.call_count, 2)
            ai.reset_mock()
            self.assertEqual(build.build_category("TW", "world", now, rows, first), (first, True))
            self.assertEqual(build.build_category("TW", "world", now, [], first), (first, False))
            ai.assert_not_called()
            self.assertEqual(build.build_category("TW", "world", now+timedelta(days=4), [], first), ([], False))

    def test_model_cannot_replace_publisher_or_link(self):
        row = dict(id="a", headline="a", excerpt="", url="https://example.org", source="p",
                   published=datetime.now(UTC).isoformat())
        with patch.object(build, "json_request", return_value={"choices": [{"message": {
            "content": '{"items":[{"id":"a","title":"b","summary":"text","url":"spoof"}]}'}}]}), \
                patch.dict(build.os.environ, DEEPSEEK_API_KEY="offline"):
            result, ok = build.build_category("US", "general", datetime.now(UTC), [row], [])
        self.assertTrue(ok)
        self.assertEqual(result[0]["url"], row["url"])
