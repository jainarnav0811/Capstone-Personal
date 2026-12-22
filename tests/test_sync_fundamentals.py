import json
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_fundamentals


class YahooFundamentalsExtractionTest(unittest.TestCase):
    def test_extracts_finite_values_and_rejects_missing_nonfinite_or_wrong_currency(self):
        info = {
            "trailingPE": 12.345,
            "forwardPE": float("inf"),
            "priceToBook": float("nan"),
            "priceToSalesTrailing12Months": 0,
            "enterpriseToEbitda": -2,
            "trailingPegRatio": None,
            "pegRatio": 1.239,
            "marketCap": 250_000_000,
            "currency": "USD",
            "returnOnEquity": 0.125,
            "returnOnAssets": 1e308,
            "operatingMargins": 0.2,
            "profitMargins": None,
            "grossMargins": -0.05,
            "debtToEquity": 150,
            "currentRatio": float("inf"),
            "trailingEps": -3.125,
            "bookValue": 21.256,
            "dividendYield": float("nan"),
            "revenueGrowth": -0.1,
            "earningsGrowth": float("inf"),
            "beta": 1.234,
            "heldPercentInsiders": 0.25,
            "heldPercentInstitutions": None,
            "sector": "Technology",
            "longBusinessSummary": "Qualitative data must not be persisted",
            "website": "https://example.invalid",
        }

        values = sync_fundamentals.extract_fundamentals(info)

        self.assertEqual(values["pe"], 12.35)
        self.assertEqual(values["fwdPe"], None)
        self.assertEqual(values["pb"], None)
        self.assertEqual(values["ps"], None)
        self.assertEqual(values["evEbitda"], None)
        self.assertEqual(values["peg"], 1.24)
        self.assertEqual(values["mktCapCr"], None)
        self.assertEqual(values["roe"], 12.5)
        self.assertEqual(values["roa"], None)
        self.assertEqual(values["opMargin"], 20.0)
        self.assertEqual(values["netMargin"], None)
        self.assertEqual(values["grossMargin"], -5.0)
        self.assertEqual(values["de"], 1.5)
        self.assertEqual(values["currRatio"], None)
        self.assertEqual(values["eps"], -3.12)
        self.assertEqual(values["bvps"], 21.26)
        self.assertEqual(values["divYield"], None)
        self.assertEqual(values["revGrowth"], -10.0)
        self.assertEqual(values["earnGrowth"], None)
        self.assertEqual(values["beta"], 1.23)
        self.assertEqual(values["insiderPct"], 25.0)
        self.assertEqual(values["instPct"], None)
        self.assertNotIn("sector", values)
        self.assertNotIn("longBusinessSummary", values)
        self.assertNotIn("website", values)
        self.assertFalse(any(
            isinstance(value, float) and not math.isfinite(value)
            for value in values.values()
        ))

    def test_market_cap_requires_inr_and_bank_debt_equity_is_omitted(self):
        info = {
            "marketCap": 1_234_567_890,
            "currency": "INR",
            "debtToEquity": 250,
            "sector": "Financial Services",
        }
        values = sync_fundamentals.extract_fundamentals(info)
        self.assertEqual(values["mktCapCr"], 123.5)
        self.assertIsNone(values["de"])

        info["sector"] = "Industrials"
        info["industry"] = "Banks - Regional"
        self.assertEqual(sync_fundamentals.extract_fundamentals(info)["de"], 2.5)

        info["sector"] = "Banks"
        self.assertIsNone(sync_fundamentals.extract_fundamentals(info)["de"])

    def test_dividend_yield_normalizes_decimal_and_percent_and_rejects_outliers(self):
        for raw, expected in ((0.012, 1.2), (1.2, 1.2), (0, 0), (0.5, None), (26, None), (-1, None)):
            with self.subTest(raw=raw):
                result = sync_fundamentals.extract_fundamentals({"dividendYield": raw})
                self.assertEqual(result["divYield"], expected)


class YahooFundamentalsResumableSyncTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.cache_path = Path(self.temporary.name) / "fundamentals.json"
        self.now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)

    def write_cache(self, data):
        self.cache_path.write_text(json.dumps({"as_of": "2026-12-01", "data": data}), encoding="utf-8")

    def test_skips_fresh_symbols_and_preserves_cached_values_after_failure(self):
        self.write_cache({
            "FRESH": {
                "checked": (self.now - timedelta(days=2)).isoformat(),
                "pe": 11.0,
            },
            "FAILED": {
                "checked": (self.now - timedelta(days=30)).isoformat(),
                "pe": 22.0,
                "longBusinessSummary": "Qualitative cache data is discarded",
                "sector": "Financial Services",
            },
        })
        calls = []

        def fetch(symbol, stock):
            calls.append(symbol)
            raise RuntimeError("temporary Yahoo failure")

        result = sync_fundamentals.sync_fundamentals(
            {"FRESH": {}, "FAILED": {}},
            fetch_info=fetch,
            cache_path=self.cache_path,
            now=self.now,
            workers=1,
        )

        saved = json.loads(self.cache_path.read_text(encoding="utf-8"))["data"]
        self.assertEqual(calls, ["FAILED"])
        self.assertEqual(result["skipped_fresh"], 1)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(saved["FAILED"]["pe"], 22.0)
        self.assertEqual(saved["FRESH"]["pe"], 11.0)
        self.assertNotIn("longBusinessSummary", saved["FAILED"])
        self.assertNotIn("sector", saved["FAILED"])

    def test_rate_limit_stops_later_batches_and_prioritizes_unchecked_core(self):
        class YFRateLimitError(Exception):
            pass

        calls = []

        def fetch(symbol, stock):
            calls.append(symbol)
            if symbol == "CORE":
                raise YFRateLimitError("limited")
            return {"trailingPE": 10}

        result = sync_fundamentals.sync_fundamentals(
            {"OTHER": {}, "CORE": {}, "LATER": {}},
            fetch_info=fetch,
            cache_path=self.cache_path,
            core_symbols={"CORE"},
            now=self.now,
            workers=1,
        )

        self.assertEqual(calls, ["CORE"])
        self.assertTrue(result["rate_limited"])
        self.assertEqual(result["fetched"], 0)
        self.assertEqual(result["total_cached"], 0)
        self.assertEqual(json.loads(self.cache_path.read_text(encoding="utf-8"))["data"], {})

    def test_oldest_checked_symbols_are_scheduled_before_newer_stale_entries(self):
        self.write_cache({
            "NEWER": {
                "checked": (self.now - timedelta(days=10)).isoformat(),
                "pe": 12,
            },
            "OLDER": {
                "checked": (self.now - timedelta(days=40)).isoformat(),
                "pe": 18,
            },
        })
        calls = []

        result = sync_fundamentals.sync_fundamentals(
            {"NEWER": {}, "OLDER": {}},
            fetch_info=lambda symbol, stock: calls.append(symbol) or {"trailingPE": 15},
            cache_path=self.cache_path,
            limit=1,
            now=self.now,
            workers=1,
        )

        self.assertEqual(calls, ["OLDER"])
        self.assertEqual(result["fetched"], 1)


if __name__ == "__main__":
    unittest.main()
