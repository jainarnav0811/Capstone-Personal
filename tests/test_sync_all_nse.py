import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_all_nse


class SyncYahooPartialFailureTest(unittest.TestCase):
    def test_failed_symbol_is_reported_preserved_and_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / ".nse-cache"
            history = cache / "history"
            history.mkdir(parents=True)
            data = root / "data"
            data.mkdir()
            (data / "prices.json").write_text("{}", encoding="utf-8")
            cached_bars = [["2025-01-02", 10, 11, 9, 10, 100]]
            original_snapshot = {
                "checked": "2025-01-02T18:00:00+05:30",
                "through": "2025-01-02",
                "listed": "2025-01-01",
                "bars": cached_bars,
            }
            with gzip.open(history / "FAIL.json.gz", "wt", encoding="utf-8") as stream:
                json.dump(original_snapshot, stream)

            failed_symbols = ["FAIL", "FAIL2", "FAIL3", "FAIL4", "FAIL5"]
            catalogue = {symbol: {"listed": "2025-01-01"} for symbol in failed_symbols}
            catalogue["GOOD"] = {"listed": "2025-01-01"}
            yfinance = types.ModuleType("yfinance")
            yfinance.config = types.SimpleNamespace(debug=types.SimpleNamespace(hide_exceptions=True))
            yfinance.Ticker = lambda symbol: symbol
            exceptions = types.ModuleType("yfinance.exceptions")
            exceptions.YFPricesMissingError = type("YFPricesMissingError", (Exception,), {})
            exceptions.YFRateLimitError = type("YFRateLimitError", (Exception,), {})
            exceptions.YFTzMissingError = type("YFTzMissingError", (Exception,), {})
            final_snapshot = {
                "date": "2025-01-03",
                "bars": {symbol: [12, 13, 11, 12, 200] for symbol in catalogue},
            }
            calls = []

            def get_bars(ticker, start, end):
                calls.append(ticker)
                symbol = ticker.removesuffix(".NS")
                if symbol in failed_symbols and calls.count(ticker) == 1:
                    raise ValueError("temporary Yahoo lookup failure")
                return [["2025-01-03", 12, 13, 11, 12, 200]]

            summary_path = root / "summary.md"
            with (
                patch.object(sync_all_nse, "CACHE", cache),
                patch.object(sync_all_nse, "HISTORY", history),
                patch.object(sync_all_nse, "load_listings", return_value=catalogue),
                patch.object(sync_all_nse, "refresh_final_snapshot", return_value=final_snapshot),
                patch.object(sync_all_nse, "get_bars", side_effect=get_bars),
                patch.object(sync_all_nse.time, "sleep"),
                patch.dict(sys.modules, {"yfinance": yfinance, "yfinance.exceptions": exceptions}),
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary_path)}),
                patch("sys.argv", ["sync_all_nse.py", "--workers", "1", "--symbols", *failed_symbols, "GOOD"]),
            ):
                original_cwd = Path.cwd()
                try:
                    os.chdir(root)
                    self.assertEqual(sync_all_nse.main(), 1)
                    with gzip.open(history / "FAIL.json.gz", "rt", encoding="utf-8") as stream:
                        self.assertEqual(json.load(stream), original_snapshot)
                    self.assertEqual(json.loads((cache / "retry.json").read_text(encoding="utf-8")), failed_symbols)
                    self.assertEqual(calls.count("GOOD.NS"), 1)
                    self.assertTrue(all(symbol in summary_path.read_text(encoding="utf-8") for symbol in failed_symbols))
                    self.assertIn("queued for retry", summary_path.read_text(encoding="utf-8"))

                    self.assertEqual(sync_all_nse.main(), 0)
                    self.assertTrue(all(calls.count(f"{symbol}.NS") == 2 for symbol in failed_symbols))
                    self.assertEqual(json.loads((cache / "retry.json").read_text(encoding="utf-8")), [])
                    with gzip.open(history / "FAIL.json.gz", "rt", encoding="utf-8") as stream:
                        self.assertEqual(json.load(stream)["bars"][-1][0], "2025-01-03")
                finally:
                    os.chdir(original_cwd)


if __name__ == "__main__":
    unittest.main()
