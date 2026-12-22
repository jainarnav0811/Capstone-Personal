"""Export daily price history in small static files for GitHub Pages."""

import json
from collections import Counter
import math
from pathlib import Path

from bar_hygiene import (
    filter_phantom_bars,
    find_cross_market_phantom_dates,
    find_phantom_bar_dates,
)
from sync_all_nse import CACHE, HISTORY, SYMBOL, load_history

FUNDAMENTAL_FIELDS = (
    "pe", "fwdPe", "pb", "ps", "evEbitda", "peg", "mktCapCr", "roe", "roa",
    "opMargin", "netMargin", "grossMargin", "de", "currRatio", "eps", "bvps",
    "divYield", "revGrowth", "earnGrowth", "beta", "insiderPct", "instPct",
)


def _read_fundamentals(path):
    if not path.is_file():
        return {"as_of": None, "data": {}}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError(f"Invalid Yahoo fundamentals data: {path}")
    return payload


def _is_finite_json_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def export_fundamentals(site, seed_path=Path("data/fundamentals.json"), cache_path=None):
    """Write compact, merged trailing ratios for the static site."""
    cache_path = cache_path or CACHE / "fundamentals.json"
    seed = _read_fundamentals(Path(seed_path))
    cache = _read_fundamentals(Path(cache_path))
    merged = {}
    for source in (seed["data"], cache["data"]):
        for symbol, values in source.items():
            if not isinstance(symbol, str) or not isinstance(values, dict):
                continue
            entry = merged.setdefault(symbol, {})
            for key in FUNDAMENTAL_FIELDS:
                value = values.get(key)
                if _is_finite_json_number(value):
                    entry[key] = value
    merged = {symbol: values for symbol, values in merged.items() if values}
    as_of = cache.get("as_of") or seed.get("as_of")
    if not isinstance(as_of, str):
        as_of = None
    payload = {"as_of": as_of, "data": merged}
    site.mkdir(parents=True, exist_ok=True)
    (site / "fundamentals.json").write_text(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=True, allow_nan=False),
        encoding="ascii",
    )
    return as_of


def export_history(site, original_prices, original_universe, final):
    final_date = final["date"]
    previous_session = max(
        (bar["date"] for bars in original_prices.values() for bar in bars if bar["date"] < final_date),
        default=None,
    )
    sectors = json.loads(Path("data/heatmap-sectors.json").read_text(encoding="utf-8"))
    heatmap_rows = []
    listing_path = CACHE / "catalogue.json"
    if not listing_path.is_file():
        raise SystemExit("The NSE sync cache is missing. Keep the last deployed site until data is available.")

    catalogue = json.loads(listing_path.read_text(encoding="utf-8"))
    if len(catalogue) < 1000:
        raise SystemExit("Incomplete NSE catalogue. Keep the last deployed site.")

    active = set(catalogue)
    for path in HISTORY.glob("*.json.gz"):
        symbol = path.name.removesuffix(".json.gz")
        if symbol not in active:
            catalogue[symbol] = {"name": symbol, "archived": True}

    history_dir = site / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    rows_by_symbol = {}
    for symbol, stock in catalogue.items():
        if not SYMBOL.fullmatch(symbol):
            raise SystemExit(f"Unexpected NSE symbol: {symbol!r}")
        cached = load_history(symbol)
        listing = stock.get("listed") or cached.get("listed") or ""
        stock["listed"] = listing or None
        old = {
            row["date"]: [row[key] for key in ("date", "o", "h", "l", "c", "v")]
            for row in original_prices.get(symbol, []) if listing <= row["date"] < final_date
        }
        old.update((bar[0], bar) for bar in cached["bars"] if listing <= bar[0] < final_date)
        if final_date >= listing and (bar := final["bars"].get(symbol)):
            old[final_date] = [final_date, *bar]
        rows_by_symbol[symbol] = [old[session] for session in sorted(old)]
        stock["checked"] = bool(cached["checked"])
        stock["listingQueried"] = bool(listing and cached.get("listed") == listing)
        stock["sector"] = original_universe.get(symbol, {}).get("sector", stock.get("board", "NSE"))

    cross_market_dates = find_cross_market_phantom_dates(
        rows_by_symbol, final_date=final_date,
    )
    available = bytes_written = removed_count = 0
    affected_symbols = set()
    cross_date_counts = Counter()
    files_written = set()
    for symbol, stock in catalogue.items():
        raw_rows = rows_by_symbol[symbol]
        phantom_dates = find_phantom_bar_dates(
            raw_rows,
            final_date=final_date,
            cross_market_dates=cross_market_dates,
        )
        rows, removed = filter_phantom_bars(raw_rows, phantom_dates)
        removed_count += len(removed)
        if removed:
            affected_symbols.add(symbol)
            cross_date_counts.update(
                row[0] for row in removed if row[0] in cross_market_dates
            )
        raw_by_date = {row[0]: row for row in raw_rows}
        if symbol in active:
            close = raw_by_date.get(final_date)
            previous = raw_by_date.get(previous_session)
            sector = sectors.get(symbol) or original_universe.get(symbol, {}).get("sector") or "Sector unclassified"
            heatmap_rows.append([
                symbol, stock.get("name") or symbol, sector, close[4] if close else None,
                previous[4] if previous else None, close[5] if close else None,
            ])
        if not rows:
            continue
        payload = json.dumps(rows, separators=(",", ":"), ensure_ascii=True)
        path = history_dir / f"{symbol}.json"
        path.write_text(payload, encoding="ascii")
        files_written.add(path)
        bytes_written += len(payload)
        first, last = rows[0], rows[-1]
        stock.update(available=True, firstDate=first[0], date=last[0], sessions=len(rows),
                     bar=last[1:], previousClose=rows[-2][4] if len(rows) > 1 else None)
        available += symbol in active

    for path in history_dir.glob("*.json"):
        if path not in files_written and SYMBOL.fullmatch(path.stem):
            path.unlink()
    export_fundamentals(site)
    fundamentals_bytes = (site / "fundamentals.json").stat().st_size
    if available < 50:
        raise SystemExit("Too few active stocks have prices. Keep the last deployed site.")
    if bytes_written + fundamentals_bytes > 950_000_000:
        raise SystemExit("Price files exceed the budget for a 1 GB GitHub Pages site.")
    latest_closes = {
        symbol: [stock["date"], stock["bar"][3], stock["previousClose"]]
        for symbol, stock in catalogue.items()
        if stock.get("available")
    }
    (site / "latest-close.json").write_text(
        json.dumps({"date": final_date, "stocks": latest_closes}, separators=(",", ":"), ensure_ascii=True),
        encoding="ascii",
    )
    (site / "heatmap.json").write_text(
        json.dumps({"date": final_date, "previous": previous_session, "stocks": heatmap_rows},
                   separators=(",", ":"), ensure_ascii=True),
        encoding="ascii",
    )
    print(f"NSE: {len(active):,} active stocks, {available:,} with history, {bytes_written / 1e6:.1f} MB of per-stock data")
    top_cross_dates = sorted(cross_date_counts.items(), key=lambda item: (-item[1], item[0]))[:5]
    formatted_dates = ", ".join(f"{day} ({count})" for day, count in top_cross_dates) or "none"
    print(
        f"NSE phantom-bar hygiene: removed {removed_count:,} bars across "
        f"{len(affected_symbols):,} symbols; top cross-market dates: {formatted_dates}"
    )
    return dict(sorted(catalogue.items()))
