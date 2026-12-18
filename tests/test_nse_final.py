from datetime import date, datetime
from pathlib import Path
import sys
import unittest
import tempfile
import json
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nse_final
import verify_nse_publish


class NSEFinalRetryTest(unittest.TestCase):
    def test_expected_session_switches_to_today_at_1630_ist(self):
        before_close = datetime(2026, 12, 17, 16, 29, tzinfo=ZoneInfo("Asia/Kolkata"))
        at_close = datetime(2026, 12, 17, 16, 30, tzinfo=ZoneInfo("Asia/Kolkata"))

        self.assertEqual(nse_final.latest_expected_session(before_close), date(2026, 12, 16))
        self.assertEqual(nse_final.latest_expected_session(at_close), date(2026, 12, 17))

    def test_latest_expected_session_skips_weekends_and_holidays(self):
        now = datetime(2026, 12, 26, 10, tzinfo=ZoneInfo("Asia/Kolkata"))

        self.assertEqual(nse_final.latest_expected_session(now), date(2026, 12, 24))

    def test_scheduled_refresh_waits_for_previous_session_before_open(self):
        now = datetime(2026, 12, 26, 10, tzinfo=ZoneInfo("Asia/Kolkata"))
        snapshot = {"date": "2026-12-24", "bars": {}}
        with (
            patch.object(nse_final, "load_snapshot", return_value=None),
            patch.object(nse_final, "wait_for_final_snapshot", return_value=snapshot) as wait,
        ):
            result = nse_final.refresh_final_snapshot(now, wait_for_today=True)

        self.assertEqual(result, snapshot)
        wait.assert_called_once_with(date(2026, 12, 24))

    def test_wait_for_final_snapshot_retries_every_ten_minutes(self):
        snapshot = {"date": "2026-12-17", "bars": {}}
        with (
            patch.object(nse_final, "fetch_report", side_effect=[None, snapshot]) as fetch,
            patch.object(nse_final, "save_snapshot", return_value=snapshot),
            patch.object(nse_final, "monotonic", side_effect=[0, 0]),
            patch.object(nse_final, "sleep") as pause,
        ):
            result = nse_final.wait_for_final_snapshot(date(2026, 12, 17))

        self.assertEqual(result, snapshot)
        self.assertEqual(fetch.call_count, 2)
        pause.assert_called_once_with(600)


class NSEClosePollTest(unittest.TestCase):
    def test_missing_report_is_a_pending_poll_not_a_publishable_close(self):
        now = datetime(2026, 12, 17, 16, 40, tzinfo=ZoneInfo("Asia/Kolkata"))
        with (
            patch.object(verify_nse_publish, "load_snapshot", return_value=None),
            patch.object(verify_nse_publish, "fetch_report", return_value=None) as fetch,
            patch.object(verify_nse_publish, "save_snapshot") as save,
        ):
            ready = verify_nse_publish.poll_nse_close(now)

        self.assertFalse(ready)
        fetch.assert_called_once_with(date(2026, 12, 17))
        save.assert_not_called()

    def test_verified_report_is_saved_before_sync_can_start(self):
        now = datetime(2026, 12, 17, 16, 40, tzinfo=ZoneInfo("Asia/Kolkata"))
        snapshot = {"date": "2026-12-17", "bars": {"ABC": [1, 2, 1, 2, 1000]}}
        with (
            patch.object(verify_nse_publish, "load_snapshot", return_value=None),
            patch.object(verify_nse_publish, "fetch_report", return_value=snapshot),
            patch.object(verify_nse_publish, "save_snapshot") as save,
        ):
            ready = verify_nse_publish.poll_nse_close(now)

        self.assertTrue(ready)
        save.assert_called_once_with(snapshot)


class ConfirmedFeedReplayTest(unittest.TestCase):
    def test_new_feed_date_seeds_replay_build(self):
        snapshot = {"date": "2026-12-18", "bars": {"ABC": [1, 2, 1, 2, 1000]}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "final-session.json"
            path.write_text(json.dumps(snapshot), encoding="ascii")
            with (
                patch.object(verify_nse_publish, "read_published_close", return_value={"date": "2026-12-17", "stocks": {"ABC": 1}}),
                patch.object(verify_nse_publish, "load_snapshot", return_value={"date": "2026-12-17"}),
                patch.object(verify_nse_publish, "save_snapshot") as save,
            ):
                self.assertTrue(verify_nse_publish.check_feed(path, seed=True))
                save.assert_called_once_with(snapshot)

    def test_current_pages_does_not_rebuild_or_seed(self):
        snapshot = {"date": "2026-12-18", "bars": {"ABC": [1, 2, 1, 2, 1000]}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "final-session.json"
            path.write_text(json.dumps(snapshot), encoding="ascii")
            with (
                patch.object(verify_nse_publish, "read_published_close", return_value={"date": "2026-12-18", "stocks": {"ABC": 2}}),
                patch.object(verify_nse_publish, "save_snapshot") as save,
            ):
                self.assertFalse(verify_nse_publish.check_feed(path, seed=True))
                save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
