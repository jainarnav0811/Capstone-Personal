from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bar_hygiene import (
    filter_phantom_bars,
    find_cross_market_phantom_dates,
    find_phantom_bar_dates,
)


def bar(day, opening, high, low, close, volume=100):
    return [day, opening, high, low, close, volume]


class PhantomBarDetectionTest(unittest.TestCase):
    def test_cross_market_snapback_spikes_are_detected_and_removed(self):
        symbol_bars = {
            "ONE": [
                bar("1998-12-24", 100, 101, 99, 100),
                bar("1998-12-25", 599, 601, 598, 600, 900),
                bar("1998-12-28", 100, 101, 99, 100),
            ],
            "TWO": [
                bar("1998-12-24", 100, 101, 99, 100),
                bar("1998-12-25", 50, 51, 49, 50, 700),
                bar("1998-12-28", 100, 101, 99, 100),
            ],
            "THREE": [
                bar("2003-04-11", 100, 101, 99, 100),
                bar("2003-04-14", 599, 601, 598, 600, 900),
                bar("2003-04-15", 100, 101, 99, 100),
            ],
            "FOUR": [
                bar("2003-04-11", 100, 101, 99, 100),
                bar("2003-04-14", 50, 51, 49, 50, 700),
                bar("2003-04-15", 100, 101, 99, 100),
            ],
        }

        dates = find_cross_market_phantom_dates(symbol_bars)

        self.assertEqual(dates, {"1998-12-25", "2003-04-14"})
        for rows in symbol_bars.values():
            day = rows[1][0]
            flagged = find_phantom_bar_dates(rows, cross_market_dates=dates)
            self.assertEqual(flagged, {day})
            original = [row[:] for row in rows]
            cleaned, removed = filter_phantom_bars(rows, flagged)
            self.assertEqual([row[0] for row in removed], [day])
            self.assertEqual([row[0] for row in cleaned], [rows[0][0], rows[2][0]])
            self.assertEqual(rows, original)

    def test_zero_volume_and_flat_spikes_are_single_symbol_signals(self):
        zero_volume = [
            bar("2020-01-01", 100, 101, 99, 100),
            bar("2020-01-02", 149, 151, 148, 150, 0),
            bar("2020-01-03", 100, 101, 99, 100),
        ]
        flat = [
            bar("2020-01-01", 100, 101, 99, 100),
            bar("2020-01-02", 150, 150, 150, 150, 500),
            bar("2020-01-03", 100, 101, 99, 100),
        ]

        self.assertEqual(find_phantom_bar_dates(zero_volume), {"2020-01-02"})
        self.assertEqual(find_phantom_bar_dates(flat), {"2020-01-02"})

    def test_genuine_split_and_gradual_crash_are_kept(self):
        split = [
            bar("2020-01-01", 100, 101, 99, 100),
            bar("2020-01-02", 50, 51, 49, 50),
            bar("2020-01-03", 50, 51, 49, 50),
        ]
        crash = [
            bar("2020-02-01", 100, 101, 99, 100),
            bar("2020-02-02", 70, 75, 68, 70, 1000),
            bar("2020-02-03", 74, 77, 72, 75, 1200),
        ]

        self.assertEqual(find_phantom_bar_dates(split), set())
        self.assertEqual(find_phantom_bar_dates(crash), set())
        self.assertEqual(filter_phantom_bars(split, set()), (split, []))
        self.assertEqual(filter_phantom_bars(crash, set()), (crash, []))

    def test_single_symbol_real_volume_snapback_without_corroboration_is_kept(self):
        rows = [
            bar("2020-03-01", 100, 101, 99, 100),
            bar("2020-03-02", 130, 160, 125, 150, 2500),
            bar("2020-03-03", 101, 103, 99, 102, 1800),
        ]

        self.assertEqual(find_phantom_bar_dates(rows), set())
        self.assertEqual(find_cross_market_phantom_dates({"ONE": rows}), set())

    def test_first_last_and_confirmed_final_bars_are_never_removed(self):
        rows = [
            bar("2020-04-01", 150, 151, 149, 150, 0),
            bar("2020-04-02", 100, 101, 99, 100),
            bar("2020-04-03", 150, 151, 149, 150, 0),
            bar("2020-04-04", 100, 101, 99, 100),
            bar("2020-04-05", 150, 151, 149, 150, 0),
        ]

        flagged = find_phantom_bar_dates(rows, final_date="2020-04-03")

        self.assertEqual(flagged, set())
        self.assertEqual(filter_phantom_bars(rows, flagged), (rows, []))

    def test_nonpositive_and_nonfinite_closes_are_skipped_safely(self):
        for previous_close in (0, -1, float("nan"), float("inf")):
            rows = [
                bar("2020-05-01", 100, 101, 99, previous_close),
                bar("2020-05-02", 150, 151, 149, 150, 0),
                bar("2020-05-03", 100, 101, 99, 100),
            ]
            self.assertEqual(find_phantom_bar_dates(rows), set())
            self.assertEqual(find_cross_market_phantom_dates({"ONE": rows}), set())


if __name__ == "__main__":
    unittest.main()
