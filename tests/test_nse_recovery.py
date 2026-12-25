import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_all_nse as sync
import verify_nse_publish as verify
import recover_history as recovery
from reconcile_listings import check
from nse_final import EXCHANGE_TIME


DAY = "2026-12-24"
NOW = datetime(2026, 12, 24, 17, 30, tzinfo=EXCHANGE_TIME)
BAR = [114, 114, 108.3, 109.5, 3862800]
STOCK = {"listed": DAY, "series": "ST"}
FINAL = {"date": DAY, "bars": {"HARITIND": BAR}}


class ReconcileTest(unittest.TestCase):
    def setUp(self):
        self.api = {"date": DAY, "listingSource": "NSE", "stocks": [
            ["HARITIND", "Harit", "Other", 109.5, None, BAR[4], DAY],
            ["IDLE", "Idle", "Other", 10, 10, None, "2026-12-23"],
        ]}
        self.live = {"date": DAY, "stocks": {"HARITIND": [DAY, 109.5, None]}}
        self.heat = {"date": DAY, "stocks": [
            ["HARITIND", "Harit", "Other", 109.5, None, BAR[4]],
            ["IDLE", "Idle", "Other", None, 10, None],
        ]}

    def test_new_listing_and_dated_carry(self):
        self.assertEqual(check(FINAL, {"HARITIND": STOCK}, self.live, self.heat, self.api), 1)
        self.assertEqual(verify.reconcile(self.api, self.live, self.heat), [])

    def test_missing_api_row_is_fatal_even_when_both_pages_match(self):
        self.api["stocks"].pop(0)
        with self.assertRaisesRegex(ValueError, "HARITIND"):
            check(FINAL, {"HARITIND": STOCK}, self.live, self.heat, self.api)

    def test_wrong_price_date_volume_or_duplicate(self):
        for value in ([DAY, 110, None], ["2026-12-23", 109.5, None]):
            pages = {"date": DAY, "stocks": {"HARITIND": value}}
            self.assertIn("HARITIND", verify.reconcile(self.api, pages, self.heat))
        self.heat["stocks"][0][5] = 0
        self.assertIn("HARITIND", verify.reconcile(self.api, self.live, self.heat))
        self.heat["stocks"].append(self.heat["stocks"][0])
        self.assertTrue(verify.reconcile(self.api, self.live, self.heat))

    def test_same_date_missing_quote_rebuilds_and_alerts_at_deadline(self):
        self.live["stocks"].clear()
        def read(filename="latest-close.json"):
            return self.heat if filename == "heatmap.json" else self.live
        with patch.object(verify, "read_published_close", side_effect=read), patch.object(
                verify, "read_close_api", return_value=self.api):
            self.assertTrue(verify.should_publish_date(DAY, self.api))
            self.assertEqual(verify.evaluate_deadline(NOW)["state"], "pending")
            self.assertEqual(verify.evaluate_deadline(NOW.replace(hour=19))["state"], "stale")

    def test_impossible_ohlc_fails(self):
        invalid = {"date": DAY, "bars": {"HARITIND": [114, 110, 108, 109.5, 100]}}
        with self.assertRaisesRegex(ValueError, "Invalid official"):
            check(invalid, {"HARITIND": STOCK}, self.live, self.heat)


class RecoveryTest(unittest.TestCase):
    def test_cooldowns_and_manual_restart(self):
        for attempt, minutes in enumerate((15, 30, 60)):
            state = recovery.record(2, attempt, DAY, NOW)
            self.assertIsNone(recovery.plan(state, DAY, NOW, True))
            self.assertEqual(recovery.plan(state, DAY, NOW + timedelta(minutes=minutes), True), attempt + 1)
        self.assertIsNone(recovery.plan(recovery.record(0, 0, DAY, NOW), DAY, NOW, True))
        self.assertEqual(recovery.plan(state, DAY, NOW, False), 0)
        self.assertEqual(recovery.plan(state, "2026-12-28", NOW, True), 0)
        with self.assertRaises(RuntimeError):
            recovery.record(1, 0, DAY, NOW)

    def test_throttling_warning_then_hard_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(recovery, "CACHE", Path(tmp)), patch.object(
                recovery, "sync", return_value=2), patch.object(recovery, "latest_expected_session", return_value=NOW.date()), patch.object(
                sys, "argv", []), patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule",
                                                         "GITHUB_OUTPUT": str(Path(tmp) / "outputs")}):
            recovery.main()
            self.assertIn("partial=true", (Path(tmp) / "outputs").read_text())
            state = recovery.record(2, 2, DAY, NOW - timedelta(days=3650))
            (Path(tmp) / "recovery.json").write_text(json.dumps(state))
            with self.assertRaisesRegex(RuntimeError, "exhausted"):
                recovery.main()

    def test_verified_close_survives_before_any_yahoo_request(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sync, "HISTORY", Path(tmp)):
            jobs = [("HARITIND", DAY, True, [])]
            pending = sync.prefer_official(jobs, {"HARITIND": STOCK}, DAY, {}, {}, set(), FINAL, NOW)
            saved = sync.load_history("HARITIND")
            self.assertEqual(saved["bars"], [[DAY, *BAR]])
            self.assertNotIn("listed", saved)
            self.assertEqual(len(pending), 1)

    def test_current_history_skips_yahoo_but_preserves_older_prices(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sync, "HISTORY", Path(tmp)):
            prior = ["2026-12-23", 100, 110, 99, 105, 1000]
            jobs = [("HARITIND", prior[0], False, [prior])]
            pending = sync.prefer_official(jobs, {"HARITIND": STOCK}, DAY, {}, {}, set(), FINAL, NOW)
            self.assertEqual(pending, [])
            self.assertEqual(sync.load_history("HARITIND")["bars"], [prior, [DAY, *BAR]])

    def test_real_sync_throttle_then_resume_without_losing_new_listing(self):
        import types
        from types import SimpleNamespace
        errors = types.ModuleType("yfinance.exceptions")
        for name in ("YFRateLimitError", "YFPricesMissingError", "YFTzMissingError"):
            setattr(errors, name, type(name, (Exception,), {}))
        yahoo = SimpleNamespace(Ticker=lambda name: name,
                                config=SimpleNamespace(debug=SimpleNamespace(hide_exceptions=True)))
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            catalogue = {"HARITIND": dict(STOCK, name="Harit", board="SME")}
            with (
                patch.object(sync, "CACHE", cache),
                patch.object(sync, "HISTORY", cache / "history"),
                patch.object(sync, "load_listings", return_value=catalogue),
                patch.object(sync, "latest_expected_session", return_value=NOW.date()),
                patch.object(sync, "refresh_final_snapshot", return_value=FINAL),
                patch.object(sync, "get_bars", side_effect=errors.YFRateLimitError()) as fetch,
                patch.object(sync.time, "sleep"),
                patch.dict(sys.modules, {"yfinance": yahoo, "yfinance.exceptions": errors}),
                patch.object(sys, "argv", ["sync_all_nse.py", "--nse-first"]),
            ):
                self.assertEqual(sync.main(), 2)
                self.assertEqual(sync.load_history("HARITIND")["bars"], [[DAY, *BAR]])
                self.assertEqual(json.loads((cache / "retry.json").read_text()), ["HARITIND"])
                fetch.side_effect = None
                fetch.return_value = []
                self.assertEqual(sync.main(), 0)
                self.assertEqual(json.loads((cache / "unresolved.json").read_text())["symbols"], ["HARITIND"])
                fetch.reset_mock()
                self.assertEqual(sync.main(), 0)
                fetch.assert_not_called()
                self.assertEqual(sync.load_history("HARITIND")["bars"], [[DAY, *BAR]])
