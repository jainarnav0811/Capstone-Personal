from datetime import date
import csv
import gzip
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nse_final
import sync_all_nse


def make_bhavcopy_payload(session, invalid_ohlc=False, invalid_volume=False):
    rows = [
        [session, f"SYM{index:04}", "EQ", "100", "10", "12", "9", "11", "STK"]
        for index in range(1000)
    ]
    rows[0] = [
        session, "ABH", "SM", "-1" if invalid_volume else "250", "10", "12", "9",
        "11" if not invalid_ohlc else "13", "STK",
    ]
    rows.append([session, "ABH", "EQ", "150", "20", "22", "19", "21", "STK"])
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(["TradDt", "TckrSymb", "SctySrs", "TtlTradgVol", "OpnPric", "HghPric", "LwPric", "ClsPric", "FinInstrmTp"])
    writer.writerows(rows)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("bhavcopy.csv", text.getvalue())
    return payload.getvalue()


class NSEBhavcopyParsingTest(unittest.TestCase):
    def test_parser_keeps_symbol_series_and_validates_traded_values(self):
        payload = make_bhavcopy_payload("2025-01-03")

        report = nse_final.parse_report_by_series(payload, "2025-01-03")

        self.assertEqual(report["bars"][("ABH", "SM")], [10, 12, 9, 11, 250])
        self.assertEqual(report["bars"][("ABH", "EQ")], [20, 22, 19, 21, 150])
        with self.assertRaisesRegex(ValueError, "different trading date"):
            nse_final.parse_report_by_series(payload, "2025-01-04")
        with self.assertRaisesRegex(ValueError, "Invalid NSE OHLC range"):
            nse_final.parse_report_by_series(
                make_bhavcopy_payload("2025-01-03", invalid_ohlc=True),
                "2025-01-03",
            )
        with self.assertRaisesRegex(ValueError, "Invalid NSE volume"):
            nse_final.parse_report_by_series(
                make_bhavcopy_payload("2025-01-03", invalid_volume=True),
                "2025-01-03",
            )

    def test_bhavcopy_only_fills_a_missing_date(self):
        existing = {"2025-01-03": ["2025-01-03", 15, 16, 14, 15, 99]}
        reports = {
            "2025-01-02": {("ABH", "SM"): [9, 11, 8, 10, 200]},
            "2025-01-03": {
                ("ABH", "SM"): [10, 12, 9, 11, 250],
                ("OTHER", "SM"): [20, 22, 19, 21, 150],
            },
        }

        added, has_report, has_match = sync_all_nse.add_missing_bhavcopy_bars(
            existing,
            "ABH",
            "SM",
            date(2025, 1, 2),
            date(2025, 1, 4),
            reports,
        )

        self.assertEqual(added, 1)
        self.assertTrue(has_report)
        self.assertTrue(has_match)
        self.assertEqual(existing["2025-01-02"], ["2025-01-02", 9, 11, 8, 10, 200])
        self.assertEqual(existing["2025-01-03"], ["2025-01-03", 15, 16, 14, 15, 99])


class NSEBhavcopyRetryTest(unittest.TestCase):
    def test_unresolved_yahoo_symbol_saves_nse_bar_and_is_retried(self):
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
            with gzip.open(history / "ABH.json.gz", "wt", encoding="utf-8") as stream:
                json.dump(original_snapshot, stream)

            catalogue = {
                "ABH": {
                    "listed": "2025-01-01", "name": "ABH Healthcare Limited",
                    "board": "SME", "series": "SM",
                },
            }
            yfinance = types.ModuleType("yfinance")
            yfinance.config = types.SimpleNamespace(debug=types.SimpleNamespace(hide_exceptions=True))
            yfinance.Ticker = lambda symbol: symbol
            exceptions = types.ModuleType("yfinance.exceptions")
            exceptions.YFPricesMissingError = type("YFPricesMissingError", (Exception,), {})
            exceptions.YFRateLimitError = type("YFRateLimitError", (Exception,), {})
            exceptions.YFTzMissingError = type("YFTzMissingError", (Exception,), {})
            tickers = []
            summary_path = root / "summary.md"

            def get_bars(ticker, start, end):
                tickers.append(ticker)
                raise exceptions.YFTzMissingError("No timezone found")

            def bhavcopy(day):
                bars = {}
                if day == date(2025, 1, 3):
                    bars[("ABH", "SM")] = [10, 12, 9, 11, 250]
                return {"date": day.isoformat(), "bars": bars}

            with (
                patch.object(sync_all_nse, "CACHE", cache),
                patch.object(sync_all_nse, "HISTORY", history),
                patch.object(sync_all_nse, "load_listings", return_value=catalogue),
                patch.object(
                    sync_all_nse, "refresh_final_snapshot",
                    return_value={"date": "2025-01-05", "bars": {}},
                ),
                patch.object(sync_all_nse, "fetch_report_by_series", side_effect=bhavcopy),
                patch.object(sync_all_nse, "get_bars", side_effect=get_bars),
                patch.object(sync_all_nse.time, "sleep"),
                patch.dict(sys.modules, {"yfinance": yfinance, "yfinance.exceptions": exceptions}),
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary_path)}),
                patch("sys.argv", ["sync_all_nse.py", "--workers", "1", "--symbols", "ABH"]),
            ):
                original_cwd = Path.cwd()
                try:
                    os.chdir(root)
                    self.assertEqual(sync_all_nse.main(), 0)
                    self.assertEqual(
                        json.loads((cache / "retry.json").read_text(encoding="utf-8")),
                        ["ABH"],
                    )
                    with gzip.open(history / "ABH.json.gz", "rt", encoding="utf-8") as stream:
                        first_run = json.load(stream)
                    self.assertEqual(first_run["bars"], [
                        *cached_bars,
                        ["2025-01-03", 10, 12, 9, 11, 250],
                    ])

                    self.assertEqual(sync_all_nse.main(), 0)
                    self.assertEqual(
                        json.loads((cache / "retry.json").read_text(encoding="utf-8")),
                        ["ABH"],
                    )
                    with gzip.open(history / "ABH.json.gz", "rt", encoding="utf-8") as stream:
                        second_run = json.load(stream)
                    self.assertEqual(second_run["bars"], first_run["bars"])
                finally:
                    os.chdir(original_cwd)

            self.assertEqual(tickers, ["ABH.NS", "ABH-SM.NS", "ABH.NS", "ABH-SM.NS"])
            summary = summary_path.read_text(encoding="utf-8")
            self.assertIn("Official NSE bhavcopy added 1 verified missing bars across 1 symbols.", summary)
            self.assertIn("Yahoo ticker/history unresolved: **1**", summary)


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
                patch.object(sync_all_nse, "fetch_report_by_series", return_value=None),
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


class YahooDatabaseLockTest(unittest.TestCase):
    def test_retries_database_lock_before_converting_history(self):
        class History:
            def iterrows(self):
                return iter([
                    (date(2025, 1, 2), {
                        "Open": 10, "High": 12, "Low": 9, "Close": 11, "Volume": 100,
                    }),
                ])

        class Ticker:
            calls = 0

            def history(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise sqlite3.OperationalError("database is locked")
                return History()

        ticker = Ticker()
        with patch.object(sync_all_nse.time, "sleep") as sleep:
            bars = sync_all_nse.get_bars(ticker, "2025-01-01", "2025-01-03")

        self.assertEqual(bars, [["2025-01-02", 10, 12, 9, 11, 100]])
        self.assertEqual(ticker.calls, 2)
        sleep.assert_called_once_with(0.2)

    def test_reraises_database_lock_after_bounded_retries(self):
        class Ticker:
            def history(self, **kwargs):
                raise sqlite3.OperationalError("database is locked")

        with patch.object(sync_all_nse.time, "sleep") as sleep:
            with self.assertRaisesRegex(sqlite3.OperationalError, "database is locked"):
                sync_all_nse.get_bars(Ticker(), "2025-01-01", "2025-01-03")

        self.assertEqual(sleep.call_count, 3)


class YahooTimezoneResolutionTest(unittest.TestCase):
    def test_sme_tickers_fall_back_per_stock_and_preserve_unresolved_cache(self):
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
            with gzip.open(history / "NOTFOUND.json.gz", "wt", encoding="utf-8") as stream:
                json.dump(original_snapshot, stream)
            signoria_bars = [["2025-01-01", 20, 21, 19, 20, 200]]
            with gzip.open(history / "SIGNORIA.json.gz", "wt", encoding="utf-8") as stream:
                json.dump({
                    **original_snapshot,
                    "bars": signoria_bars,
                }, stream)

            catalogue = {
                "ABH": {"listed": "2025-01-01", "name": "ABH Healthcare Limited", "board": "SME"},
                "NOTFOUND": {"listed": "2025-01-01", "name": "Not Found Industries Limited", "board": "SME"},
                "SIGNORIA": {"listed": "2025-01-01", "name": "Signoria Creation Limited", "board": "SME"},
            }
            yfinance = types.ModuleType("yfinance")
            yfinance.config = types.SimpleNamespace(debug=types.SimpleNamespace(hide_exceptions=True))
            yfinance.Ticker = lambda symbol: symbol
            exceptions = types.ModuleType("yfinance.exceptions")
            exceptions.YFPricesMissingError = type("YFPricesMissingError", (Exception,), {})
            exceptions.YFRateLimitError = type("YFRateLimitError", (Exception,), {})
            exceptions.YFTzMissingError = type("YFTzMissingError", (Exception,), {})
            final_snapshots = iter((
                {"date": "2025-01-05", "bars": {}},
                {"date": "2025-01-02", "bars": {}},
            ))
            tickers = []
            summary_path = root / "summary.md"
            signoria_alias_bars = [
                ["2025-01-02", 22, 23, 21, 22, 300],
                ["2025-01-03", 23, 24, 22, 23, 350],
                ["2025-01-04", 24, 25, 23, 24, 400],
            ]

            def get_bars(ticker, start, end):
                tickers.append(ticker)
                if ticker == "ABH.NS":
                    raise exceptions.YFTzMissingError("No timezone found")
                if ticker == "ABH-SM.NS":
                    return [["2025-01-02", 10, 11, 9, 10, 100]]
                if ticker == "SIGNORIA.NS":
                    return [["2025-01-02", 21, 22, 20, 21, 250]]
                if ticker == "SIGNORIA-SM.NS":
                    return signoria_alias_bars
                return []

            with (
                patch.object(sync_all_nse, "CACHE", cache),
                patch.object(sync_all_nse, "HISTORY", history),
                patch.object(sync_all_nse, "load_listings", return_value=catalogue),
                patch.object(
                    sync_all_nse, "refresh_final_snapshot",
                    side_effect=lambda now: next(final_snapshots),
                ),
                patch.object(sync_all_nse, "fetch_report_by_series", return_value=None),
                patch.object(sync_all_nse, "get_bars", side_effect=get_bars),
                patch.object(sync_all_nse.time, "sleep"),
                patch.dict(sys.modules, {"yfinance": yfinance, "yfinance.exceptions": exceptions}),
                patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary_path)}),
                patch(
                    "sys.argv",
                    ["sync_all_nse.py", "--workers", "1", "--symbols", "ABH", "SIGNORIA", "NOTFOUND"],
                ),
            ):
                original_cwd = Path.cwd()
                try:
                    os.chdir(root)
                    self.assertEqual(sync_all_nse.main(), 0)
                    self.assertEqual(
                        json.loads((cache / "retry.json").read_text(encoding="utf-8")),
                        ["NOTFOUND"],
                    )
                    with gzip.open(history / "NOTFOUND.json.gz", "rt", encoding="utf-8") as stream:
                        self.assertEqual(json.load(stream), original_snapshot)

                    with patch("sys.argv", ["sync_all_nse.py", "--workers", "1", "--symbols", "NOTFOUND"]):
                        self.assertEqual(sync_all_nse.main(), 0)
                finally:
                    os.chdir(original_cwd)

            self.assertEqual(tickers, [
                "ABH.NS", "ABH-SM.NS", "SIGNORIA.NS", "SIGNORIA-SM.NS",
                "NOTFOUND.NS", "NOTFOUND-SM.NS", "NOTFOUND.NS", "NOTFOUND-SM.NS",
            ])
            with gzip.open(history / "NOTFOUND.json.gz", "rt", encoding="utf-8") as stream:
                saved_snapshot = json.load(stream)
            self.assertEqual(saved_snapshot, original_snapshot)
            with gzip.open(history / "SIGNORIA.json.gz", "rt", encoding="utf-8") as stream:
                signoria_snapshot = json.load(stream)
            self.assertEqual(signoria_snapshot["bars"], [*signoria_bars, *signoria_alias_bars])
            with gzip.open(history / "ABH.json.gz", "rt", encoding="utf-8") as stream:
                self.assertEqual(json.load(stream)["bars"], [["2025-01-02", 10, 11, 9, 10, 100]])
            self.assertEqual(json.loads((cache / "retry.json").read_text(encoding="utf-8")), ["NOTFOUND"])
            summary = summary_path.read_text(encoding="utf-8")
            self.assertIn(
                "NOTFOUND -> NOTFOUND.NS, NOTFOUND-SM.NS (Not Found Industries Limited)",
                summary,
            )
            self.assertIn("Yahoo ticker/history unresolved: **1**", summary)
            self.assertIn("Existing cached bars for these listings were preserved", summary)


if __name__ == "__main__":
    unittest.main()
