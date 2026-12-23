import unittest

from scripts.sync_company_filings import canonical, parse


class FilingTests(unittest.TestCase):
    def items(self, issuer="Test &amp; Co Limited", url="https://nsearchives.nseindia.com/item"):
        xml = f"""<rss><channel><item><title>{issuer}</title><link>{url}</link>
        <pubDate>10-Dec-2026 16:00:00</pubDate>
        <description>AS ON DATE : 30-Sep-2026 | PR_AND_PRGRP: 45.2 | PUBLIC_VAL: 54.8</description>
        </item></channel></rss>"""
        return list(parse(xml, "Shareholding_Pattern", {canonical("Test and Co Ltd."): "TEST"}))

    def test_matching_and_reporting_period(self):
        symbol, row = self.items()[0]
        self.assertEqual(symbol, "TEST")
        self.assertEqual(row["period"], "30-Sep-2026")
        self.assertEqual(row["promoter"], 45.2)
        self.assertEqual(row["public"], 54.8)

    def test_other_company_excluded(self):
        self.assertEqual(self.items("Test and Co Life Limited"), [])

    def test_untrusted_url_excluded(self):
        self.assertEqual(self.items(url="https://example.org/filing"), [])

    def test_empty_feed_is_an_error(self):
        with self.assertRaises(ValueError):
            list(parse("<rss/>", "Financial_Results", {}))
