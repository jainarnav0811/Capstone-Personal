"""Use the publisher's exact listing files for Pages and check each official close."""
import json
from pathlib import Path
import shutil
import sys

from nse_final import load_snapshot
from nse_research import listings
from sync_all_nse import CACHE, LISTINGS, atomic_json, load_listings
from verify_nse_publish import read_close_api, reconcile


def prepare(folder, final):
    path = folder / "nse-close.json"
    api = read_close_api(path) if path.exists() else None
    shared = api and api.get("listingSource") and api["date"] == final["date"]
    CACHE.mkdir(exist_ok=True)
    if shared:
        for filename, *_ in LISTINGS:
            shutil.copyfile(folder / filename, CACHE / filename)
    else:
        print("::warning::Matching API listings unavailable. Refreshing directly from NSE.")
    catalogue = load_listings(bool(shared))
    if set(listings(CACHE)) != set(catalogue):
        raise ValueError("Different price and research catalogues")
    atomic_json(CACHE / "catalogue.json", catalogue)


def check(final, catalogue, pages, heatmap, api=None):
    day = final["date"]
    expected = []
    for symbol, stock in catalogue.items():
        if stock["listed"] > day or symbol not in final["bars"]:
            continue
        o, high, low, close, volume = final["bars"][symbol]
        if not (0 < low <= min(o, close) <= max(o, close) <= high and volume > 0):
            raise ValueError(f"Invalid official OHLC or volume for {symbol}")
        expected.append([symbol, "", "", close, None, volume, day])
    if not expected:
        raise ValueError("No eligible trades matched the listing snapshot")
    errors = reconcile({"date": day, "stocks": expected}, pages, heatmap)
    if api:
        errors.extend(reconcile(api, pages, heatmap))
        actual = {row[0]: (row[3], row[5], row[6]) for row in api["stocks"]}
        errors.extend(r[0] for r in expected if actual.get(r[0]) != (r[3], r[5], day))
    if errors:
        raise ValueError(f"Close discrepancies on {day}: {sorted(set(errors))[:40]}")
    print(f"Verified {len(expected)} eligible NSE closes against generated prices and heatmap.")
    return len(expected)


if __name__ == "__main__":
    mode, folder = sys.argv[1], Path(sys.argv[2])
    final = load_snapshot()
    if mode == "prepare":
        prepare(folder, final)
    elif mode == "check":
        path = folder / "nse-close.json"
        api = read_close_api(path) if path.exists() else None
        def read(path):
            return json.loads(path.read_text(encoding="utf-8"))
        check(final, read(CACHE / "catalogue.json"), read(Path("site/latest-close.json")),
              read(Path("site/heatmap.json")), api if api and api.get("listingSource")
              and api["date"] == final["date"] else None)
    else:
        raise SystemExit("Expected prepare or check")
