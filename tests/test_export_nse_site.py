import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_nse_site
import sync_all_nse


class NSEHistoryExportHygieneTest(unittest.TestCase):
    def test_export_filters_phantom_bars_without_mutating_cache_or_final_close(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / ".nse-cache"
            history = cache / "history"
            history.mkdir(parents=True)
            site = root / "site"
            final_date = "2020-01-06"
            symbols = ["SYMA", "SYMB"] + [f"ACTIVE{index:04}" for index in range(48)]
            catalogue = {
                symbol: {"name": symbol, "listed": "2020-01-01", "board": "NSE"}
                for symbol in symbols
            }
            catalogue.update({
                f"EMPTY{index:04}": {"name": "Empty", "listed": "2020-01-01", "board": "NSE"}
                for index in range(950)
            })
            (cache / "catalogue.json").write_text(json.dumps(catalogue), encoding="utf-8")

            for symbol in ("SYMA", "SYMB"):
                snapshot = {
                    "checked": "2020-01-06T18:00:00+05:30",
                    "listed": "2020-01-01",
                    "bars": [
                        ["2020-01-01", 100, 101, 99, 100, 100],
                        ["2020-01-02", 149, 151, 148, 150, 500],
                        ["2020-01-03", 101, 102, 100, 101, 100],
                    ],
                }
                with gzip.open(history / f"{symbol}.json.gz", "wt", encoding="utf-8") as stream:
                    json.dump(snapshot, stream)

            raw_cache_bytes = {
                symbol: (history / f"{symbol}.json.gz").read_bytes()
                for symbol in ("SYMA", "SYMB")
            }
            original_prices = {
                symbol: [{
                    "date": "2020-01-03", "o": 101, "h": 102, "l": 100, "c": 101, "v": 100,
                }]
                for symbol in symbols
            }
            final = {
                "date": final_date,
                "bars": {symbol: [102, 103, 101, 102, 200] for symbol in symbols},
            }
            output = StringIO()
            with (
                patch.object(export_nse_site, "CACHE", cache),
                patch.object(export_nse_site, "HISTORY", history),
                patch.object(sync_all_nse, "HISTORY", history),
                redirect_stdout(output),
            ):
                exported = export_nse_site.export_history(
                    site, original_prices, {}, final,
                )

            for symbol in ("SYMA", "SYMB"):
                exported_bars = json.loads((site / "history" / f"{symbol}.json").read_text(encoding="utf-8"))
                self.assertEqual([row[0] for row in exported_bars], [
                    "2020-01-01", "2020-01-03", final_date,
                ])
                self.assertEqual(exported[symbol]["firstDate"], "2020-01-01")
                self.assertEqual(exported[symbol]["date"], final_date)
                self.assertEqual(exported[symbol]["sessions"], 3)
                self.assertEqual(exported[symbol]["bar"], [102, 103, 101, 102, 200])
                self.assertEqual(exported[symbol]["previousClose"], 101)
                self.assertEqual((history / f"{symbol}.json.gz").read_bytes(), raw_cache_bytes[symbol])

            heatmap = json.loads((site / "heatmap.json").read_text(encoding="utf-8"))
            self.assertEqual(heatmap["stocks"][0][3:5], [102, 101])
            latest = json.loads((site / "latest-close.json").read_text(encoding="utf-8"))
            self.assertEqual(latest["stocks"]["SYMA"], [final_date, 102, 101])
            self.assertIn("removed 2 bars across 2 symbols", output.getvalue())
            self.assertIn("2020-01-02 (2)", output.getvalue())


if __name__ == "__main__":
    unittest.main()
