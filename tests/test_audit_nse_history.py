import gzip
import json
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from io import StringIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_nse_history


def write_history(cache, symbol, bars, listed=None):
    history = cache / "history"
    history.mkdir(parents=True, exist_ok=True)
    snapshot = {"listed": listed, "bars": bars}
    with gzip.open(history / f"{symbol}.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(snapshot, stream)


def bar(day, opening, closing):
    return [day, opening, max(opening, closing), min(opening, closing), closing, 100]


class NSEHistoryAuditTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.cache = self.root / ".nse-cache"
        self.cache.mkdir()

    def make_report(self, catalogue, final_date, adjustments=None, sessions=None):
        (self.cache / "catalogue.json").write_text(json.dumps(catalogue), encoding="utf-8")
        return audit_nse_history.build_report(
            self.cache,
            {"date": final_date},
            adjustments or {},
            sessions or {date.fromisoformat(final_date)},
        )

    def test_listing_coverage_counts_early_gaps_and_stale_symbols(self):
        latest = date(2026, 12, 21)
        catalogue = {
            "EXACT": {"board": "Mainboard", "listed": "2026-12-21"},
            "SEVEN": {"board": "SME", "listed": "2026-12-01"},
            "THIRTY": {"board": "Mainboard", "listed": "2026-11-01"},
            "OLD": {"board": "SME", "listed": "2020-01-01"},
            "EMPTY": {"board": "Mainboard", "listed": "2026-12-01"},
        }
        write_history(self.cache, "EXACT", [bar("2026-12-21", 10, 10)], "2026-12-21")
        write_history(self.cache, "SEVEN", [bar("2026-12-08", 10, 10)], "2026-12-01")
        write_history(self.cache, "THIRTY", [bar("2026-12-01", 10, 10)], "2026-11-01")
        write_history(self.cache, "OLD", [bar("2022-01-02", 10, 10), bar("2026-12-01", 11, 11)], "2020-01-01")

        sessions = {
            latest,
            *(latest - timedelta(days=offset) for offset in range(1, 30)
              if (latest - timedelta(days=offset)).weekday() < 5),
        }
        report = self.make_report(catalogue, latest.isoformat(), sessions=sessions)

        self.assertEqual(report["active_listings"], {"total": 5, "mainboard": 3, "sme": 2, "other": 0})
        self.assertEqual(report["cached_symbols_with_bars"], 4)
        self.assertEqual(report["symbols_missing_or_empty"], ["EMPTY"])
        self.assertEqual(report["symbols_queried_from_listing_date"], 4)
        self.assertEqual(report["listing_date_coverage"]["exact"], 1)
        self.assertEqual(report["listing_date_coverage"]["within_7_days"], 2)
        self.assertEqual(report["listing_date_coverage"]["within_30_days"], 3)
        self.assertEqual(
            report["listing_date_coverage"]["missing_more_than_1_year"],
            [{
                "symbol": "OLD",
                "board": "SME",
                "listed": "2020-01-01",
                "first_bar": "2022-01-02",
                "gap_days": 732,
            }],
        )
        self.assertEqual(report["stale_symbols"][0]["symbol"], "OLD")
        self.assertGreater(report["stale_symbols"][0]["trading_days_behind"], 7)

    def test_split_sized_overnight_gap_is_reported_and_normal_move_ignored(self):
        catalogue = {
            "SPLIT": {"board": "Mainboard", "listed": "2020-01-01"},
            "NORMAL": {"board": "SME", "listed": "2020-01-01"},
        }
        write_history(
            self.cache,
            "SPLIT",
            [bar("2020-01-01", 100, 100), bar("2020-01-02", 50, 49)],
            "2020-01-01",
        )
        write_history(
            self.cache,
            "NORMAL",
            [bar("2020-01-01", 100, 100), bar("2020-01-02", 110, 120)],
            "2020-01-01",
        )

        report = self.make_report(
            catalogue,
            "2020-01-02",
            adjustments={"SPLIT": [{"before": "2020-02-01", "factor": 0.5}]},
            sessions={date(2020, 1, 2)},
        )

        self.assertEqual(len(report["jumps"]), 1)
        anomaly = report["jumps"][0]
        self.assertEqual(anomaly["symbol"], "SPLIT")
        self.assertEqual(anomaly["board"], "Mainboard")
        self.assertEqual(anomaly["date"], "2020-01-02")
        self.assertEqual(anomaly["prev_close"], 100)
        self.assertEqual(anomaly["open"], 50)
        self.assertEqual(anomaly["close"], 49)
        self.assertEqual(anomaly["likely_ratio"], "2:1")
        self.assertEqual(anomaly["move_type"], "overnight and close-to-close")
        self.assertEqual(anomaly["overnight_gap_pct"], -50)

    def test_anomalies_are_classified_and_markdown_breaks_down_counts(self):
        catalogue = {
            "SPLIT": {"board": "Mainboard", "listed": "2020-01-01"},
            "PHANTOM_A": {"board": "Mainboard", "listed": "2020-01-01"},
            "PHANTOM_B": {"board": "SME", "listed": "2020-01-01"},
            "MOVE": {"board": "SME", "listed": "2020-01-01"},
        }
        write_history(self.cache, "SPLIT", [
            bar("2020-01-01", 100, 100), bar("2020-01-02", 50, 50),
            bar("2020-01-03", 50, 50), bar("2020-01-04", 51, 51),
        ], "2020-01-01")
        for symbol in ("PHANTOM_A", "PHANTOM_B"):
            write_history(self.cache, symbol, [
                bar("2020-01-01", 100, 100),
                ["2020-01-02", 149, 151, 148, 150, 500],
                bar("2020-01-03", 101, 101),
                bar("2020-01-04", 102, 102),
            ], "2020-01-01")
        write_history(self.cache, "MOVE", [
            bar("2020-01-01", 100, 100),
            ["2020-01-02", 140, 146, 139, 145, 500],
            bar("2020-01-03", 149, 151),
            bar("2020-01-04", 150, 150),
        ], "2020-01-01")

        report = self.make_report(catalogue, "2020-01-04")
        by_symbol = {item["symbol"]: item for item in report["jumps"]}

        self.assertEqual(by_symbol["SPLIT"]["kind"], "potential_split")
        self.assertEqual(by_symbol["PHANTOM_A"]["kind"], "phantom_spike")
        self.assertEqual(by_symbol["PHANTOM_B"]["kind"], "phantom_spike")
        self.assertEqual(by_symbol["MOVE"]["kind"], "large_move")
        self.assertEqual(report["anomaly_classification"], {
            "phantom_spike": 2, "potential_split": 1, "large_move": 1,
        })
        markdown = audit_nse_history.render_markdown(report)
        self.assertIn("Phantom holiday spikes (filtered on export): **2**", markdown)
        self.assertIn("Remaining potential splits: **1**", markdown)
        self.assertIn("Other large moves: **1**", markdown)
        self.assertLess(markdown.index("### Remaining potential splits"), markdown.index("### Phantom holiday spikes"))

    def test_existing_adjustments_file_marks_matching_anomaly_as_known(self):
        adjustments_path = audit_nse_history.ROOT / "data" / "adjustments.json"
        adjustments = json.loads(adjustments_path.read_text(encoding="utf-8"))
        catalogue = {"TRENT": {"board": "Mainboard", "listed": "2025-12-30"}}
        write_history(
            self.cache,
            "TRENT",
            [bar("2025-12-30", 100, 100), bar("2025-12-31", 50, 50)],
            "2025-12-30",
        )

        report = self.make_report(catalogue, "2026-01-02", adjustments)

        self.assertEqual(len(report["jumps"]), 1)
        self.assertTrue(report["jumps"][0]["known_adjustment"])

    def test_nonpositive_and_nonfinite_prices_do_not_divide_by_zero(self):
        catalogue = {"INVALID": {"board": "Mainboard", "listed": "2020-01-01"}}
        write_history(
            self.cache,
            "INVALID",
            [
                bar("2020-01-01", 1, 0),
                bar("2020-01-02", 0, 10),
                ["2020-01-03", float("nan"), 12, 8, 10, 100],
                bar("2020-01-04", 10, 11),
            ],
            "2020-01-01",
        )

        report = self.make_report(catalogue, "2020-01-04", sessions={date(2020, 1, 4)})

        self.assertEqual(report["jumps"], [])
        self.assertGreater(report["invalid_bar_count"], 0)

    def test_missing_cache_has_clear_non_traceback_exit(self):
        missing = self.root / "missing-cache"
        stderr = StringIO()

        with patch("sys.stderr", stderr):
            result = audit_nse_history.main(["--cache-dir", str(missing)])

        self.assertEqual(result, 2)
        self.assertIn("NSE cache directory is missing", stderr.getvalue())

        empty_cache = self.root / "empty-cache"
        empty_cache.mkdir()
        stderr = StringIO()
        with patch("sys.stderr", stderr), patch.object(audit_nse_history, "ROOT", self.root):
            result = audit_nse_history.main(["--cache-dir", str(empty_cache)])
        self.assertEqual(result, 2)
        self.assertIn("NSE cache catalogue is missing", stderr.getvalue())

    def test_cli_writes_json_and_markdown_reports(self):
        data_dir = self.root / "data"
        data_dir.mkdir()
        (data_dir / "final-session.json").write_text(
            '{"date":"2020-01-02","bars":{"ONE":[12,12,11,12,200]}}', encoding="utf-8",
        )
        (data_dir / "adjustments.json").write_text("{}", encoding="utf-8")
        (data_dir / "prices.json").write_text(
            '{"ONE":[{"date":"2020-01-01","o":9,"h":10,"l":8,"c":9,"v":50}]}',
            encoding="utf-8",
        )
        catalogue = {"ONE": {"board": "Mainboard", "listed": "2020-01-01"}}
        write_history(self.cache, "ONE", [bar("2020-01-01", 10, 10)], "2020-01-01")
        (self.cache / "catalogue.json").write_text(json.dumps(catalogue), encoding="utf-8")
        json_path = self.root / "reports" / "audit.json"
        summary_path = self.root / "reports" / "audit.md"

        with patch.object(audit_nse_history, "ROOT", self.root):
            result = audit_nse_history.main([
                "--cache-dir", str(self.cache),
                "--json-out", str(json_path),
                "--summary-out", str(summary_path),
            ])

        self.assertEqual(result, 0)
        report = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(report["cached_symbols_with_bars"], 1)
        self.assertEqual(report["export_estimate"]["valid_rows"], 2)
        self.assertEqual(
            report["export_estimate"]["bytes"],
            len(json.dumps([
                bar("2020-01-01", 10, 10),
                ["2020-01-02", 12, 12, 11, 12, 200],
            ], separators=(",", ":")).encode("ascii")),
        )
        self.assertIn("NSE listing-date history audit", summary_path.read_text(encoding="utf-8"))

    def test_markdown_caps_early_history_table_at_fifty(self):
        report = {
            "latest_confirmed_session": "2026-12-21",
            "threshold": 0.30,
            "active_listings": {"total": 0, "mainboard": 0, "sme": 0},
            "cached_symbols_with_bars": 0,
            "symbols_missing_or_empty": [],
            "symbols_queried_from_listing_date": 0,
            "listing_date_coverage": {
                "exact": 0,
                "within_7_days": 0,
                "within_30_days": 0,
                "missing_more_than_1_year": [
                    {"symbol": f"S{i}", "board": "Mainboard", "listed": "2000-01-01",
                     "first_bar": "2002-01-01", "gap_days": 731}
                    for i in range(51)
                ],
            },
            "export_estimate": {"mb": 0, "budget_mb": 950},
            "compressed_cache": {"mb": 0},
            "stale_symbols": [],
            "jumps": [],
            "anomaly_classification": {"phantom_spike": 0, "potential_split": 0, "large_move": 0},
            "history_errors": [],
            "invalid_bar_count": 0,
        }

        markdown = audit_nse_history.render_markdown(report)

        self.assertEqual(markdown.count("| Mainboard |"), 50)
        self.assertIn("Showing 50 of 51", markdown)


if __name__ == "__main__":
    unittest.main()
