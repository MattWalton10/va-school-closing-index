import os, sys, unittest
from datetime import date, datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import check_status as c

NOW = datetime(2026, 12, 7, 6, 0, tzinfo=c.TZ)
TODAY = date(2026, 12, 7)

class Scan(unittest.TestCase):
    def s(self, text):
        return [(d.isoformat(), st) for d, st, _ in c.scan(text, TODAY, NOW)]

    def test_closed_today(self):
        self.assertEqual(self.s("Due to snow and icy roads, all schools are closed today, Monday, December 7."),
                         [("2026-12-07", "closed")])

    def test_delay_tomorrow(self):
        self.assertEqual(self.s("Because of the winter weather forecast, schools will open on a two-hour delay tomorrow."),
                         [("2026-12-08", "delay")])

    def test_closed_beats_delay(self):
        r = self.s("UPDATE: Schools are closed today due to weather. Earlier: two-hour delay today for snow.")
        self.assertEqual(r, [("2026-12-07", "closed")])

    def test_breaks_and_unrelated_are_ignored(self):
        self.assertEqual(self.s("Schools are closed today through January 2 for winter break."), [])
        self.assertEqual(self.s("Weather: sunny. Schools closed on Thanksgiving."), [])
        self.assertEqual(self.s("Two-hour delay schedule for snow days is posted on our website."), [])

    def test_other_dates_ignored(self):
        self.assertEqual(self.s("Nominate a teacher today! Schools Closed Friday, November 20, 2026 due to snow and ice."), [])
        self.assertEqual(self.s("Due to snow, schools are closed Tuesday, Dec. 8."), [("2026-12-08", "closed")])
        # same weekday as today but a different date
        self.assertEqual(self.s("Due to icy roads, schools closed Monday, November 30."), [])

    def test_news_items_and_names(self):
        doc = ("<rss><channel><item><title>Virginia Beach schools closed Monday due to snow</title>"
               "<link>https://example.com/a</link><pubDate>Mon, 07 Dec 2026 05:10:00 -0500</pubDate>"
               "<description><![CDATA[<p>Snow and ice close several Hampton Roads divisions.</p>]]></description></item></channel></rss>")
        items = c.feed_items(doc)
        self.assertEqual(items[0][1], "https://example.com/a")
        self.assertIn("Virginia Beach schools closed Monday", items[0][0])
        self.assertEqual(c.scan(items[0][0], TODAY, NOW)[0][1], "closed")
        self.assertIn("Virginia Beach", c.base_names("Virginia Beach", "Virginia Beach City Public Schools"))
        self.assertIn("Norfolk", c.base_names("Norfolk", "Norfolk Public Schools"))

    def test_page_text(self):
        t, x = c.page_text("<html><title>Test &amp; Co</title><script>closed today</script><p>Hello <b>world</b></p>")
        self.assertEqual(t, "Test & Co"); self.assertNotIn("closed", x); self.assertIn("Hello world", x)

if __name__ == "__main__":
    unittest.main()
