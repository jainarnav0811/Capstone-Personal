import unittest
from scripts.nse_research import changes, listings, DATA
from scripts.sync_company_filings import unique_issuers


class NSEResearchTests(unittest.TestCase):
    def test_active_lists(self):
        stocks = listings(DATA / "nse-listings")
        self.assertEqual(stocks["RELIANCE"]["isin"],"INE002A01018")
        self.assertIn("SME", {r["board"] for r in stocks.values()})

    def test_ambiguous_issuers(self):
        rows = {"A":{"name":"Example Ltd."},"B":{"name":"Example Limited"},
                "C":{"name":"A & B Ltd."},"D-RE":{"name":"Rights Ltd."}}
        self.assertEqual(unique_issuers(rows),{"aandbltd":"C"})

    def test_short_history(self):
        self.assertIsNone(changes([]))
        row=["2026-10-01",1,1,1,20,10]
        self.assertEqual(changes([row])["periods"],[])
        newer=["2026-10-02",1,1,1,15,12]
        self.assertEqual(changes([row,newer])["periods"][0]["change"],-25)

    def test_sessions(self):
        bars=[[str(i),1,1,1,100+i,12] for i in range(21)]
        self.assertEqual(changes(bars)["periods"][-1],dict(bars=20,start="0",change=20))
