#!/usr/bin/env python3
"""Cache Yahoo Finance daily prices from each stock's NSE listing date."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, datetime, timedelta
import gzip
import io
from itertools import islice
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from nse_final import MARKET_HOLIDAYS, fetch_report_by_series, latest_expected_session, refresh_final_snapshot

CACHE = Path(".nse-cache")
HISTORY = CACHE / "history"
LISTINGS = (
    ("mainboard.csv", "Mainboard", {"EQ", "BE", "BZ"}, (
        "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
        "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv",
    )),
    ("sme.csv", "SME", {"SM", "ST", "SZ"}, (
        "https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv",
        "https://archives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv",
    )),
)
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&_.-]*")
SEED_LISTINGS = Path(__file__).resolve().parents[1] / "data" / "nse-listings"
BHAVCOPY_LOOKBACK_DAYS = 7


def yahoo_tickers(symbol, board):
    tickers = (f"{symbol}.NS",)
    if board == "SME":
        tickers += (f"{symbol}-SM.NS",)
    return tickers


def read_listing(text, board, allowed_series):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    fields = {field.strip().upper().replace("_", " "): field for field in (reader.fieldnames or [])}
    series_column = fields.get("SERIES") or fields.get("SECURITY SERIES")
    name_column = fields.get("NAME OF COMPANY") or fields.get("COMPANY NAME") or fields.get("NAME OF THE COMPANY")
    date_column = fields.get("DATE OF LISTING")
    if not (series_column and name_column and date_column and "SYMBOL" in fields):
        raise ValueError(f"Unexpected {board} CSV headings: {reader.fieldnames}")
    rows = {}
    for row in reader:
        symbol = (row[fields["SYMBOL"]] or "").strip().upper()
        series = (row[series_column] or "").strip().upper()
        if SYMBOL.fullmatch(symbol) and series in allowed_series:
            raw_date = row[date_column].strip()
            date_format = "%d-%b-%Y" if len(raw_date.rsplit("-", 1)[-1]) == 4 else "%d-%b-%y"
            listed = datetime.strptime(raw_date, date_format).date().isoformat()
            rows.setdefault(symbol, {
                "name": row[name_column].strip(), "board": board, "series": series, "listed": listed,
            })
    if len(rows) < (1000 if board == "Mainboard" else 50):
        raise ValueError(f"Only {len(rows)} stocks in the {board} CSV")
    return rows


def load_listings(use_saved, stale=None):
    catalogue = {}
    for filename, board, series, urls in reversed(LISTINGS):
        path = CACHE / filename
        if not use_saved:
            failures = []
            for url in urls:
                try:
                    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"})
                    with urlopen(request, timeout=25) as response:
                        text = response.read().decode("utf-8-sig")
                    records = read_listing(text, board, series)
                    baseline = path if path.exists() else SEED_LISTINGS / filename
                    if baseline.exists():
                        prior = read_listing(baseline.read_text(encoding="utf-8-sig"), board, series)
                        if len(records) < 0.95 * len(prior):
                            raise ValueError(f"Unexpected drop in {board} listings")
                except (OSError, ValueError) as error:
                    failures.append(str(error))
                else:
                    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
                    break
            else:
                fallback = path if path.exists() else SEED_LISTINGS / filename
                if not fallback.exists():
                    raise RuntimeError(f"Could not load {board}: {'; '.join(failures)}. Save the official CSV as {path}.")
                if fallback != path:
                    path.write_bytes(fallback.read_bytes())
                if stale is not None:
                    stale.append(board)
                print(f"::warning::{board}: refresh failed, using {fallback}")
        records = read_listing(path.read_text(encoding="utf-8-sig"), board, series)
        catalogue.update(records)
        print(f"{board}: {len(records):,} listed stocks")
    return dict(sorted(catalogue.items()))


def atomic_json(path, payload, compressed=False):
    pending = path.with_suffix(path.suffix + ".tmp")
    opener = gzip.open if compressed else open
    with opener(pending, "wt", encoding="utf-8") as stream:
        json.dump(payload, stream, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    pending.replace(path)


def load_history(symbol):
    path = HISTORY / f"{symbol}.json.gz"
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            return json.load(stream)
    return {"checked": "", "bars": []}


def load_retries(catalogue):
    path = CACHE / "retry.json"
    if not path.exists():
        return set()
    symbols = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(symbols, list) or any(not isinstance(symbol, str) for symbol in symbols):
        raise ValueError(f"Invalid Yahoo retry list in {path}")
    return set(symbols) & catalogue.keys()


def get_bars(ticker, start, end):
    for attempt in range(4):
        try:
            result = ticker.history(start=start, end=end, interval="1d", auto_adjust=False, timeout=12)
            break
        except Exception as error:
            if "database is locked" not in str(error).casefold() or attempt == 3:
                raise
            time.sleep(0.2 * (2 ** attempt))
    bars = []
    for session, row in result.iterrows():
        prices = [float(row[key]) for key in ("Open", "High", "Low", "Close")]
        if any(not math.isfinite(price) or price <= 0 for price in prices):
            continue
        volume = float(row["Volume"])
        opening, high, low, close = (round(price, 2) for price in prices)
        if min(opening, low, close) <= 0:
            continue
        bars.append([session.strftime("%Y-%m-%d"), opening, max(high, opening, close),
                     min(low, opening, close), close, int(volume) if math.isfinite(volume) and volume > 0 else 0])
    return bars


def add_missing_bhavcopy_bars(bars, symbol, series, start, through, reports):
    added = 0
    has_session_report = has_matching_bar = False
    for session, report in sorted(reports.items()):
        session_date = date.fromisoformat(session)
        if not start <= session_date < through:
            continue
        has_session_report = True
        values = report.get((symbol, series))
        if values is None:
            continue
        has_matching_bar = True
        if session not in bars:
            bars[session] = [session, *values]
            added += 1
    return added, has_session_report, has_matching_bar


def report_bhavcopy_recovery(added_bars, added_symbols, no_matching_symbols, unavailable_reports):
    lines = [
        f"Official NSE bhavcopy added {added_bars} verified missing bars across "
        f"{len(added_symbols)} symbols.",
    ]
    if no_matching_symbols:
        lines.append(
            f"No matching positive-volume NSE row in fetched sessions for "
            f"{len(no_matching_symbols)} symbols: {', '.join(sorted(no_matching_symbols))}."
        )
    if unavailable_reports:
        lines.append(
            "NSE bhavcopy reports could not be verified and will be retried: "
            + ", ".join(f"{session} ({error})" for session, error in sorted(unavailable_reports.items()))
        )
    print("\n".join(lines))
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write("\n### Official NSE bhavcopy recovery\n\n")
            stream.write("".join(f"- {line}\n" for line in lines))


def report(catalogue, attempted, failures, unavailable, retry_symbols, unresolved_symbols, note):
    available = checked = backfilled = at_listing = 0
    for symbol in catalogue:
        snapshot = load_history(symbol)
        listed = catalogue[symbol]["listed"]
        checked += bool(snapshot["checked"])
        available += bool(snapshot["bars"])
        backfilled += snapshot.get("listed") == listed
        at_listing += bool(snapshot["bars"] and snapshot["bars"][0][0] == listed)
    lines = [
        f"**{len(catalogue):,}** active NSE listings",
        f"**{available:,}** have daily price history in the cache",
        f"**{backfilled:,}** have been queried from the NSE listing date",
        f"**{at_listing:,}** have a price bar dated on their NSE listing day",
        f"**{checked - available:,}** checked but have no price history",
        f"**{len(catalogue) - checked:,}** awaiting their first Yahoo Finance result",
        f"This run made **{attempted:,}** symbol requests, with **{failures:,}** errors and **{unavailable:,}** empty responses",
        f"Symbols queued for retry: **{', '.join(sorted(retry_symbols)) or 'none'}**",
        f"Yahoo ticker/history unresolved: **{len(unresolved_symbols):,}**",
    ]
    if unresolved_symbols:
        unresolved = ", ".join(
            f"{symbol} -> {', '.join(yahoo_tickers(symbol, catalogue[symbol].get('board')))} "
            f"({catalogue[symbol]['name']})"
            for symbol in sorted(unresolved_symbols)
        )
        lines.extend((
            "Existing cached bars for these listings were preserved; no Yahoo prices were added.",
            f"Unresolved NSE listings: {unresolved}",
        ))
    print("\n".join(lines).replace("**", ""))
    print(note)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as stream:
            stream.write("### Expanded NSE data sync\n\n")
            stream.write("".join(f"- {line}\n" for line in lines))
            stream.write(f"\n{note}\n")


def prefer_official(jobs, catalogue, through, reports, failures, retries, final, now):
    """Save verified rows for every symbol before Yahoo can interrupt a batch."""
    outstanding = []
    day = date.fromisoformat(through)
    cutoff = day - timedelta(days=BHAVCOPY_LOOKBACK_DAYS)
    for symbol, listed, backfill, bars in jobs:
        old = {b[0]: b for b in bars if listed <= b[0] <= through}
        last = max(old, default="")
        series = catalogue[symbol]["series"]
        added, _, _ = add_missing_bhavcopy_bars(old, symbol, series, max(cutoff, date.fromisoformat(listed)), day, reports)
        close = final["bars"].get(symbol)
        if close:
            old[through] = [through, *close]
        rows = sorted(old.values())
        complete = (not any(d > last for d in failures) and not backfill and symbol not in retries and
                    last >= cutoff.isoformat() and bool(close))
        if added or close:
            saved = load_history(symbol)
            # A newly recovered close alone does not imply a full listing-date backfill.
            saved.update(bars=rows, through=through if complete else saved.get("through"),
                         checked=now.isoformat(timespec="seconds"))
            atomic_json(HISTORY / f"{symbol}.json.gz", saved, compressed=True)
        if not complete:
            outstanding.append((symbol, listed, backfill, rows))
    print(f"NSE first: {len(jobs)-len(outstanding)} histories current without Yahoo, "
          f"{len(outstanding)} still queued.")
    return outstanding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saved-listings", action="store_true", help="Use the downloaded NSE CSV files")
    parser.add_argument("--catalogue-only", action="store_true", help="Update the list of names without pulling prices")
    parser.add_argument("--symbols", nargs="+", help="Limit Yahoo requests to specific NSE symbols")
    parser.add_argument("--limit", type=int, help="Maximum number of Yahoo requests on this run")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4, help="Parallel Yahoo requests, from 1 to 4")
    parser.add_argument("--max-minutes", type=int, default=25, help="Stop starting download batches after this many minutes")
    parser.add_argument("--nse-first", action="store_true", help="Apply verified NSE sessions before optional Yahoo lookups")
    parser.add_argument("--refresh", action="store_true", help="Recheck symbols already attempted today")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.max_minutes < 1:
        parser.error("--max-minutes must be positive")
    deadline = time.monotonic() + 60 * args.max_minutes
    HISTORY.mkdir(parents=True, exist_ok=True)
    catalogue = load_listings(args.saved_listings)
    atomic_json(CACHE / "catalogue.json", catalogue)
    print(f"NSE catalogue: {len(catalogue):,} distinct stocks")
    if args.catalogue_only:
        return 0

    import yfinance as yf
    from yfinance.exceptions import YFPricesMissingError, YFRateLimitError, YFTzMissingError

    yf.config.debug.hide_exceptions = False
    core = json.loads(Path("data/prices.json").read_text(encoding="utf-8"))
    symbols = list(dict.fromkeys(symbol.upper() for symbol in (args.symbols or catalogue)))
    for symbol in symbols:
        if symbol not in catalogue:
            parser.error(f"{symbol} does not appear in the current NSE list")
    retry_symbols = load_retries(catalogue)
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    final = refresh_final_snapshot(now)
    through = final["date"]
    if args.nse_first and through < latest_expected_session(now).isoformat():
        print("::warning::NSE close pending. Retaining the current cache for a later recovery slot.")
        return 4
    end = (date.fromisoformat(through) + timedelta(days=1)).isoformat()
    if not args.symbols:
        def last_check(symbol):
            path = HISTORY / f"{symbol}.json.gz"
            return path.stat().st_mtime if path.exists() else 0
        symbols.sort(key=lambda symbol: (symbol not in retry_symbols, last_check(symbol)))

    def pending():
        for symbol in symbols:
            cached = load_history(symbol)
            listed = catalogue[symbol]["listed"]
            if listed > through:
                continue
            bars = cached["bars"]
            backfill = cached.get("listed") != listed
            if symbol not in retry_symbols and not backfill and not args.refresh and cached.get("through") == through and bars and bars[-1][0] >= through:
                continue
            bars = bars or [
                [bar[key] for key in ("date", "o", "h", "l", "c", "v")]
                for bar in core.get(symbol, [])
            ]
            yield symbol, listed, backfill, bars

    jobs = list(islice(pending(), args.limit))
    through_date = date.fromisoformat(through)
    bhavcopy_start = {}
    bhavcopy_days = set()
    for job in jobs:
        symbol, listed = job[:2]
        recent_start = max(date.fromisoformat(listed), through_date - timedelta(days=BHAVCOPY_LOOKBACK_DAYS))
        bhavcopy_start[symbol] = recent_start
        day = recent_start
        while day < through_date:
            bhavcopy_days.add(day)
            day += timedelta(days=1)

    bhavcopy_reports = {}
    bhavcopy_report_failures = {}
    for day in sorted(bhavcopy_days):
        try:
            report_data = fetch_report_by_series(day)
        except RuntimeError as error:
            bhavcopy_report_failures[day.isoformat()] = str(error)
        else:
            if report_data:
                bhavcopy_reports[day.isoformat()] = report_data["bars"]
            elif day.weekday() < 5 and day.isoformat() not in MARKET_HOLIDAYS:
                bhavcopy_report_failures[day.isoformat()] = "no official archive found on either NSE host"

    incremental = args.nse_first and not args.refresh and not args.symbols
    if incremental:
        jobs = prefer_official(jobs, catalogue, through, bhavcopy_reports, bhavcopy_report_failures,
                               retry_symbols, final, now)
        # Do not repeatedly query permanent misses on every retry within the same session.
        missing_path = CACHE / "unresolved.json"
        prior = json.loads(missing_path.read_text()) if missing_path.exists() else {}
        deferred = set(prior["symbols"]) if prior.get("date") == through else set()
        jobs = [job for job in jobs if job[0] not in deferred]

    def download(job):
        symbol, listed, backfill, bars = job
        old = {bar[0]: bar for bar in bars if listed <= bar[0] < through}
        start = listed
        if old and not backfill:
            start = max(listed, (date.fromisoformat(max(old)) - timedelta(days=7)).isoformat())
        fresh = []
        ticker_symbols = yahoo_tickers(symbol, catalogue[symbol].get("board"))
        timezone_error = False
        yahoo_error = None
        for ticker_symbol in ticker_symbols:
            try:
                candidate_bars = get_bars(yf.Ticker(ticker_symbol), start, end)
            except YFPricesMissingError:
                continue
            except YFTzMissingError:
                timezone_error = True
                continue
            except Exception as error:
                yahoo_error = error
                break
            candidate_bars = [
                bar for bar in candidate_bars if listed <= bar[0] < through
            ]
            if len(candidate_bars) > len(fresh):
                fresh = candidate_bars
        lookup_unresolved = not fresh and (timezone_error or len(ticker_symbols) > 1 or incremental)
        if yahoo_error is None:
            for bar in fresh:
                if incremental:
                    old.setdefault(bar[0], bar)
                else:
                    old[bar[0]] = bar
        bhavcopy_added, has_session_report, has_matching_bar = add_missing_bhavcopy_bars(
            old,
            symbol,
            catalogue[symbol].get("series"),
            bhavcopy_start[symbol],
            through_date,
            bhavcopy_reports,
        )
        if bar := final["bars"].get(symbol):
            old[through] = [through, *bar]
        return (
            symbol, listed, sorted(old.values()), bool(fresh), yahoo_error, lookup_unresolved,
            bhavcopy_added, has_session_report, has_matching_bar,
        )

    attempted = 0
    failures = 0
    unavailable = 0
    rate_limited = False
    failed_symbols = set()
    resolved_symbols = set()
    unresolved_symbols = set()
    bhavcopy_added_bars = 0
    bhavcopy_added_symbols = set()
    bhavcopy_no_matching_symbols = set()

    def save_bhavcopy_progress(symbol, listed, bars):
        historical_bars = [bar for bar in bars if bar[0] < through]
        if historical_bars:
            snapshot = {
                "checked": now.isoformat(timespec="seconds"),
                "through": through,
                "listed": listed,
                "bars": historical_bars,
            }
            atomic_json(HISTORY / f"{symbol}.json.gz", snapshot, compressed=True)

    with ThreadPoolExecutor(args.workers) as pool:
        jobs_iter = iter(jobs)
        while time.monotonic() < deadline and (batch := list(islice(jobs_iter, args.workers))):
            for (
                symbol, listed, bars, has_fresh, error, lookup_unresolved,
                added_bars, has_session_report, has_matching_bar,
            ) in pool.map(download, batch):
                attempted += 1
                bhavcopy_added_bars += added_bars
                if added_bars:
                    bhavcopy_added_symbols.add(symbol)
                if (error or lookup_unresolved) and has_session_report and not has_matching_bar:
                    bhavcopy_no_matching_symbols.add(symbol)
                if isinstance(error, YFRateLimitError):
                    print(f"{symbol}: Yahoo Finance rate limit")
                    rate_limited = True
                    failed_symbols.add(symbol)
                    if added_bars:
                        save_bhavcopy_progress(symbol, listed, bars)
                elif error:
                    failures += 1
                    failed_symbols.add(symbol)
                    print(f"{symbol}: {error!s}")
                    if added_bars:
                        save_bhavcopy_progress(symbol, listed, bars)
                else:
                    unavailable += not has_fresh
                    if lookup_unresolved:
                        unresolved_symbols.add(symbol)
                        if added_bars:
                            save_bhavcopy_progress(symbol, listed, bars)
                            print(f"{symbol}: Yahoo remains unresolved; added {added_bars} verified NSE bhavcopy bar(s)")
                        else:
                            print(
                                f"{symbol}: Yahoo returned no history for any of "
                                f"{', '.join(yahoo_tickers(symbol, catalogue[symbol].get('board')))}; "
                                "no Yahoo bars added; cached history left unchanged"
                            )
                        continue
                    resolved_symbols.add(symbol)
                    snapshot = {"checked": now.isoformat(timespec="seconds"), "through": through, "listed": listed, "bars": bars}
                    atomic_json(HISTORY / f"{symbol}.json.gz", snapshot, compressed=True)
                    if bars:
                        print(f"{symbol}: {len(bars):,} cached daily bars through {bars[-1][0]}")
                    else:
                        print(f"{symbol}: Yahoo returned no history")
            if rate_limited:
                break
            time.sleep(0.4)
    if incremental:
        review = deferred | unresolved_symbols
        if review:
            print(f"::warning::{len(review)} unresolved Yahoo symbols saved in unresolved.json. "
                  "Verified NSE data retained. Retry on the next trading session.")
        atomic_json(missing_path, {"date": through, "symbols": sorted(review)})
    retry_symbols.update(failed_symbols)
    retry_symbols.difference_update(resolved_symbols)
    retry_symbols.update(unresolved_symbols)
    atomic_json(CACHE / "retry.json", sorted(retry_symbols))
    if rate_limited:
        report(catalogue, attempted, failures, unavailable, retry_symbols, unresolved_symbols, "Yahoo rate-limited the run. Saved progress will carry into the next scheduled run.")
        report_bhavcopy_recovery(
            bhavcopy_added_bars, bhavcopy_added_symbols, bhavcopy_no_matching_symbols,
            bhavcopy_report_failures,
        )
        return 1 if failures else 2
    if time.monotonic() >= deadline:
        note = "The run reached its time budget. The next scheduled run will continue from the cache."
    elif failures:
        note = "Some requests failed. Cached prices were preserved and failed requests can be retried on the next run."
    else:
        note = f"Refresh target: {through} (IST). Individual tickers can have earlier last-traded dates."
    report(catalogue, attempted, failures, unavailable, retry_symbols, unresolved_symbols, note)
    report_bhavcopy_recovery(
        bhavcopy_added_bars, bhavcopy_added_symbols, bhavcopy_no_matching_symbols,
        bhavcopy_report_failures,
    )
    if failed_symbols:
        return 1
    return 3 if args.nse_first and attempted < len(jobs) else 0


if __name__ == "__main__":
    raise SystemExit(main())
