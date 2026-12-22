#!/usr/bin/env python3
"""Audit cached NSE listing-date history and flag large daily price moves."""

import argparse
from collections import Counter
from datetime import date, timedelta
import gzip
import json
import math
import os
from pathlib import Path
import sys

from nse_final import MARKET_HOLIDAYS
from bar_hygiene import (
    DEFAULT_SNAPBACK_TOLERANCE,
    filter_phantom_bars,
    find_cross_market_phantom_dates,
    find_phantom_bar_dates,
)

ROOT = Path(__file__).resolve().parents[1]
EXPORT_BUDGET_BYTES = 950_000_000
SPLIT_RATIOS = (2, 3, 5, 10)


class AuditInputError(Exception):
    """Raised when required audit input is missing or malformed."""


def parse_date(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def read_history(path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            snapshot = json.load(stream)
    except (OSError, EOFError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, f"{type(error).__name__}: {error}"
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("bars", []), list):
        return None, "history must be an object containing a bars list"
    return snapshot, None


def _numeric(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _valid_export_row(row):
    if not isinstance(row, list) or len(row) < 6:
        return False
    prices = [_numeric(value) for value in row[1:5]]
    volume = _numeric(row[5])
    return (
        all(value is not None and value > 0 for value in prices)
        and volume is not None
        and volume >= 0
    )


def _valid_date_bars(bars):
    rows = []
    for row in bars:
        if isinstance(row, list) and row and (bar_date := parse_date(row[0])):
            rows.append((bar_date, row))
    return sorted(rows, key=lambda item: item[0])


def _likely_split_ratio(previous_close, opening, closing, threshold):
    candidates = []
    if opening > 0 and (previous_close / opening - 1) > threshold:
        candidates.append(previous_close / opening)
    if closing > 0 and (previous_close / closing - 1) > threshold:
        candidates.append(previous_close / closing)
    for observed in candidates:
        for ratio in SPLIT_RATIOS:
            if abs(observed - ratio) <= ratio * 0.05:
                return f"{ratio}:1"
    return None


def _known_adjustment(adjustments, symbol, event_date):
    for adjustment in adjustments.get(symbol, []):
        if not isinstance(adjustment, dict):
            continue
        before = parse_date(adjustment.get("before"))
        if before and event_date < before:
            return True
    return False


def _scan_jumps(symbol, board, rows, adjustments, threshold, phantom_dates):
    anomalies = []
    for index, (current_date, row) in enumerate(rows):
        if len(row) < 5:
            continue
        previous_row = rows[index - 1][1] if index else None
        if not isinstance(previous_row, (list, tuple)) or len(previous_row) < 5:
            continue
        opening = _numeric(row[1])
        closing = _numeric(row[4])
        previous_close = _numeric(previous_row[4])
        if previous_close is None or previous_close <= 0 or opening is None or opening <= 0 or closing is None or closing <= 0:
            continue

        pct_change = (closing / previous_close - 1) * 100
        overnight_gap = (opening / previous_close - 1) * 100
        intraday_change = (closing / opening - 1) * 100
        close_jump = abs(pct_change) >= threshold * 100
        gap_jump = abs(overnight_gap) >= threshold * 100
        if not close_jump and not gap_jump:
            continue

        if close_jump and gap_jump:
            move_type = "overnight and close-to-close"
        elif gap_jump:
            move_type = "overnight"
        else:
            move_type = "close-to-close"
        likely_ratio = _likely_split_ratio(previous_close, opening, closing, threshold)
        following_row = rows[index + 1][1] if index + 1 < len(rows) else None
        following_close = (
            _numeric(following_row[4])
            if isinstance(following_row, (list, tuple)) and len(following_row) > 4
            else None
        )
        snapped_back = (
            following_close is not None
            and following_close > 0
            and abs(following_close / previous_close - 1) <= DEFAULT_SNAPBACK_TOLERANCE
        )
        kind = (
            "phantom_spike" if current_date.isoformat() in phantom_dates
            else "potential_split" if likely_ratio and not snapped_back
            else "large_move"
        )
        anomalies.append({
            "symbol": symbol,
            "board": board or "Unknown",
            "date": current_date.isoformat(),
            "prev_close": previous_close,
            "open": opening,
            "close": closing,
            "pct_change": round(pct_change, 4),
            "overnight_gap_pct": round(overnight_gap, 4),
            "intraday_pct": round(intraday_change, 4),
            "move_type": move_type,
            "likely_ratio": likely_ratio,
            "known_adjustment": _known_adjustment(
                adjustments, symbol, current_date,
            ),
            "kind": kind,
        })
    return anomalies


def _trading_sessions_from_prices(path, final_date):
    sessions = set()
    try:
        prices = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return sessions
    if not isinstance(prices, dict):
        return sessions
    for bars in prices.values():
        if not isinstance(bars, list):
            continue
        for row in bars:
            value = row.get("date") if isinstance(row, dict) else row[0] if isinstance(row, list) and row else None
            if session := parse_date(value):
                sessions.add(session)
    if sessions:
        sessions.add(final_date)
    return sessions


def _trading_days_between(last_date, final_date, sessions):
    if sessions:
        actual_sessions = sum(
            last_date < session <= final_date for session in sessions
        )
        return actual_sessions
    current = last_date + timedelta(days=1)
    count = 0
    while current <= final_date:
        if current.weekday() < 5 and current.isoformat() not in MARKET_HOLIDAYS:
            count += 1
        current += timedelta(days=1)
    return count


def build_report(
    cache_dir, final_session, adjustments, trading_sessions, threshold=0.30,
    original_prices=None, final_bars=None,
):
    catalogue_path = cache_dir / "catalogue.json"
    if not catalogue_path.is_file():
        raise AuditInputError(f"NSE cache catalogue is missing: {catalogue_path}")
    try:
        catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AuditInputError(f"Could not read NSE cache catalogue: {error}") from error
    if not isinstance(catalogue, dict):
        raise AuditInputError(f"NSE cache catalogue must contain a JSON object: {catalogue_path}")

    final_date = parse_date(final_session.get("date"))
    if final_date is None:
        raise AuditInputError("data/final-session.json has no valid confirmed session date.")
    if not isinstance(adjustments, dict):
        raise AuditInputError("data/adjustments.json must contain a JSON object.")
    original_prices = original_prices if isinstance(original_prices, dict) else {}
    final_bars = final_bars if isinstance(final_bars, dict) else {}

    board_counts = Counter(
        (stock.get("board") if isinstance(stock, dict) else None) or "Unknown"
        for stock in catalogue.values()
    )
    snapshots = {}
    history_errors = []
    history_paths = sorted((cache_dir / "history").glob("*.json.gz"))
    for path in history_paths:
        symbol = path.name.removesuffix(".json.gz")
        snapshot, error = read_history(path)
        if error:
            history_errors.append({"symbol": symbol, "error": error})
        else:
            snapshots[symbol] = snapshot

    missing_or_empty = []
    backfilled = []
    listing_exact = []
    listing_within_7 = []
    listing_within_30 = []
    early_gaps = []
    stale_symbols = []
    anomalies = []
    invalid_bar_count = 0

    for symbol, stock in catalogue.items():
        stock = stock if isinstance(stock, dict) else {}
        listing_date = parse_date(stock.get("listed"))
        snapshot = snapshots.get(symbol)
        bars = snapshot.get("bars", []) if snapshot else []
        rows = _valid_date_bars(bars)
        if rows:
            for _, row in rows:
                if not _valid_export_row(row):
                    invalid_bar_count += 1
        else:
            missing_or_empty.append(symbol)

        if not snapshot:
            continue
        if listing_date and snapshot.get("listed") == listing_date.isoformat():
            backfilled.append(symbol)
        if not listing_date or not rows:
            continue

        first_date = rows[0][0]
        gap_days = (first_date - listing_date).days
        if gap_days < 0:
            continue
        if gap_days == 0:
            listing_exact.append(symbol)
        if gap_days <= 7:
            listing_within_7.append(symbol)
        if gap_days <= 30:
            listing_within_30.append(symbol)
        if gap_days > 365:
            early_gaps.append({
                "symbol": symbol,
                "board": stock.get("board") or "Unknown",
                "listed": listing_date.isoformat(),
                "first_bar": first_date.isoformat(),
                "gap_days": gap_days,
            })

        last_date = rows[-1][0]
        stale_days = _trading_days_between(last_date, final_date, trading_sessions)
        if stale_days > 7:
            stale_symbols.append({
                "symbol": symbol,
                "board": stock.get("board") or "Unknown",
                "last_bar": last_date.isoformat(),
                "trading_days_behind": stale_days,
            })

    bars_by_symbol = {
        symbol: [row for _, row in _valid_date_bars(snapshot.get("bars", []))]
        for symbol, snapshot in snapshots.items()
    }
    cross_market_dates = find_cross_market_phantom_dates(
        bars_by_symbol, final_date=final_date.isoformat(), spike_threshold=threshold,
    )
    phantom_dates_by_symbol = {
        symbol: find_phantom_bar_dates(
            bars, final_date=final_date.isoformat(), spike_threshold=threshold,
            cross_market_dates=cross_market_dates,
        )
        for symbol, bars in bars_by_symbol.items()
    }
    for symbol, snapshot in snapshots.items():
        stock = catalogue.get(symbol, {})
        board = stock.get("board") if isinstance(stock, dict) else None
        rows = _valid_date_bars(snapshot.get("bars", []))
        phantom_dates = phantom_dates_by_symbol[symbol]
        raw_anomalies = _scan_jumps(
            symbol, board, rows, adjustments, threshold, phantom_dates,
        )
        anomalies.extend(item for item in raw_anomalies if item["kind"] == "phantom_spike")
        cleaned_bars, _ = filter_phantom_bars(
            [row for _, row in rows], phantom_dates,
        )
        cleaned_rows = _valid_date_bars(cleaned_bars)
        anomalies.extend(_scan_jumps(
            symbol, board, cleaned_rows, adjustments, threshold, set(),
        ))
        if symbol not in catalogue:
            invalid_bar_count += sum(not _valid_export_row(row) for _, row in rows)

    export_bytes = 0
    valid_export_rows = 0
    for symbol in set(catalogue) | set(snapshots):
        stock = catalogue.get(symbol, {})
        stock = stock if isinstance(stock, dict) else {}
        snapshot = snapshots.get(symbol, {})
        listing_date = parse_date(stock.get("listed") or snapshot.get("listed")) or date.min
        export_rows = {}
        for item in original_prices.get(symbol, []):
            if not isinstance(item, dict):
                continue
            item_date = parse_date(item.get("date"))
            row = [
                item.get("date"), item.get("o"), item.get("h"),
                item.get("l"), item.get("c"), item.get("v"),
            ]
            if item_date and listing_date <= item_date < final_date and _valid_export_row(row):
                export_rows[item_date] = row
        for item_date, row in _valid_date_bars(snapshot.get("bars", [])):
            if listing_date <= item_date < final_date and _valid_export_row(row):
                export_rows[item_date] = row
        final_bar = final_bars.get(symbol)
        final_row = [final_date.isoformat(), *final_bar] if isinstance(final_bar, list) else []
        if final_date >= listing_date and _valid_export_row(final_row):
            export_rows[final_date] = final_row
        rows = [export_rows[day] for day in sorted(export_rows)]
        valid_export_rows += len(rows)
        if rows:
            export_bytes += len(json.dumps(
                rows, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
            ).encode("ascii"))

    early_gaps.sort(key=lambda item: (-item["gap_days"], item["symbol"]))
    stale_symbols.sort(key=lambda item: (-item["trading_days_behind"], item["symbol"]))
    anomalies.sort(key=lambda item: (item["date"], item["symbol"]))
    anomaly_counts = Counter(item["kind"] for item in anomalies)
    cache_bytes = sum(path.stat().st_size for path in cache_dir.rglob("*") if path.is_file())
    return {
        "status": "ok",
        "latest_confirmed_session": final_date.isoformat(),
        "threshold": threshold,
        "active_listings": {
            "total": len(catalogue),
            "mainboard": board_counts.get("Mainboard", 0),
            "sme": board_counts.get("SME", 0),
            "other": sum(count for board, count in board_counts.items() if board not in {"Mainboard", "SME"}),
        },
        "cached_symbols_with_bars": len(catalogue) - len(missing_or_empty),
        "symbols_missing_or_empty": sorted(missing_or_empty),
        "symbols_queried_from_listing_date": len(backfilled),
        "listing_date_coverage": {
            "exact": len(listing_exact),
            "within_7_days": len(listing_within_7),
            "within_30_days": len(listing_within_30),
            "missing_more_than_1_year": early_gaps,
        },
        "stale_symbols": stale_symbols,
        "jumps": anomalies,
        "anomaly_classification": {
            "phantom_spike": anomaly_counts["phantom_spike"],
            "potential_split": anomaly_counts["potential_split"],
            "large_move": anomaly_counts["large_move"],
        },
        "history_errors": history_errors,
        "invalid_bar_count": invalid_bar_count,
        "export_estimate": {
            "bytes": export_bytes,
            "mb": round(export_bytes / 1_000_000, 2),
            "budget_bytes": EXPORT_BUDGET_BYTES,
            "budget_mb": EXPORT_BUDGET_BYTES / 1_000_000,
            "valid_rows": valid_export_rows,
        },
        "compressed_cache": {
            "bytes": cache_bytes,
            "mb": round(cache_bytes / 1_000_000, 2),
        },
    }


def render_markdown(report):
    coverage = report["listing_date_coverage"]
    classifications = report["anomaly_classification"]
    lines = [
        "## NSE listing-date history audit",
        "",
        f"- Latest confirmed session: **{report['latest_confirmed_session']}**",
        f"- Large-move threshold: **{report['threshold']:.0%}**",
        f"- Active listings: **{report['active_listings']['total']:,}** "
        f"(Mainboard **{report['active_listings']['mainboard']:,}**, "
        f"SME **{report['active_listings']['sme']:,}**)",
        f"- Symbols with cached bars: **{report['cached_symbols_with_bars']:,}**",
        f"- Symbols missing/empty: **{len(report['symbols_missing_or_empty']):,}**",
        f"- Queried from listing date: **{report['symbols_queried_from_listing_date']:,}**",
        f"- First bar on listing date: **{coverage['exact']:,}**",
        f"- First bar within 7 days: **{coverage['within_7_days']:,}**",
        f"- First bar within 30 days: **{coverage['within_30_days']:,}**",
        f"- Export estimate: **{report['export_estimate']['mb']:.2f} MB** "
        f"of **{report['export_estimate']['budget_mb']:.0f} MB** budget",
        f"- Compressed cache: **{report['compressed_cache']['mb']:.2f} MB**",
        f"- Symbols stale by more than 7 trading days: **{len(report['stale_symbols']):,}**",
        f"- Large-move anomalies: **{len(report['jumps']):,}**",
        f"- Phantom holiday spikes (filtered on export): **{classifications['phantom_spike']:,}**",
        f"- Remaining potential splits: **{classifications['potential_split']:,}**",
        f"- Other large moves: **{classifications['large_move']:,}**",
        f"- Invalid bars skipped in estimates: **{report['invalid_bar_count']:,}**",
        "",
        "### Missing more than one year of early history",
        "",
        "| Symbol | Board | Listing date | First bar | Missing days |",
        "| --- | --- | --- | --- | ---: |",
    ]
    for item in coverage["missing_more_than_1_year"][:50]:
        lines.append(
            f"| {item['symbol']} | {item['board']} | {item['listed']} | "
            f"{item['first_bar']} | {item['gap_days']} |"
        )
    if len(coverage["missing_more_than_1_year"]) > 50:
        lines.append(
            f"\nShowing 50 of {len(coverage['missing_more_than_1_year']):,}; "
            "the JSON report contains the full list."
        )
    anomaly_sections = (
        ("potential_split", "Remaining potential splits", 200),
        ("large_move", "Other large moves", 200),
        ("phantom_spike", "Phantom holiday spikes filtered on export", 50),
    )
    for kind, title, limit in anomaly_sections:
        group = [item for item in report["jumps"] if item["kind"] == kind]
        lines.extend((
            "",
            f"### {title}",
            "",
            "| Symbol | Board | Date | Previous close | Open | Close | Change | Overnight gap | Likely ratio | Known adjustment |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ))
        for item in group[:limit]:
            lines.append(
                f"| {item['symbol']} | {item['board']} | {item['date']} | "
                f"{item['prev_close']:g} | {item['open']:g} | {item['close']:g} | "
                f"{item['pct_change']:.2f}% | {item['overnight_gap_pct']:.2f}% | "
                f"{item['likely_ratio'] or '—'} | {'yes' if item['known_adjustment'] else 'no'} |"
            )
        if not group:
            lines.append("| — | — | — | — | — | — | — | — | — | — |")
        if len(group) > limit:
            lines.append(f"\nShowing {limit} of {len(group):,}; see the full JSON report.")
    if report["stale_symbols"]:
        lines.extend(("", "### Stalest symbols", "", "| Symbol | Board | Last bar | Trading days behind |",
                      "| --- | --- | --- | ---: |"))
        for item in report["stale_symbols"][:50]:
            lines.append(
                f"| {item['symbol']} | {item['board']} | {item['last_bar']} | "
                f"{item['trading_days_behind']} |"
            )
        if len(report["stale_symbols"]) > 50:
            lines.append(f"\nShowing 50 of {len(report['stale_symbols']):,}; see the full JSON report.")
    if report["history_errors"]:
        lines.extend(("", f"History files that could not be read: **{len(report['history_errors']):,}**."))
    return "\n".join(lines) + "\n"


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".nse-cache")
    parser.add_argument("--json-out", type=Path, help="Write the complete JSON audit report to this file")
    parser.add_argument("--summary-out", type=Path, help="Append Markdown to this file (defaults to GITHUB_STEP_SUMMARY)")
    parser.add_argument("--jump-threshold", type=float, default=0.30, help="Absolute jump threshold, as a fraction (default: 0.30)")
    args = parser.parse_args(argv)
    if not math.isfinite(args.jump_threshold) or args.jump_threshold <= 0:
        parser.error("--jump-threshold must be a positive finite number")

    if not args.cache_dir.is_dir():
        print(f"NSE cache directory is missing: {args.cache_dir}", file=sys.stderr)
        return 2
    if not (args.cache_dir / "catalogue.json").is_file():
        print(f"NSE cache catalogue is missing: {args.cache_dir / 'catalogue.json'}", file=sys.stderr)
        return 2
    try:
        final_session = json.loads((ROOT / "data" / "final-session.json").read_text(encoding="utf-8"))
        adjustments = json.loads((ROOT / "data" / "adjustments.json").read_text(encoding="utf-8"))
        prices = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        print(f"Could not read audit inputs: {error}", file=sys.stderr)
        return 2
    try:
        if not isinstance(final_session, dict):
            raise AuditInputError("data/final-session.json must contain a JSON object.")
        final_date = parse_date(final_session.get("date"))
        if final_date is None:
            raise AuditInputError("data/final-session.json has no valid confirmed session date.")
        sessions = _trading_sessions_from_prices(ROOT / "data" / "prices.json", final_date)
        report = build_report(
            args.cache_dir, final_session, adjustments, sessions, args.jump_threshold,
            prices, final_session.get("bars", {}),
        )
    except AuditInputError as error:
        print(str(error), file=sys.stderr)
        return 2

    markdown = render_markdown(report)
    if args.json_out:
        _write_text(args.json_out, json.dumps(report, indent=2, ensure_ascii=True) + "\n")
    if args.summary_out:
        _write_text(args.summary_out, markdown)
    elif summary_env := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary_env).open("a", encoding="utf-8") as stream:
            stream.write(markdown)
    else:
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
