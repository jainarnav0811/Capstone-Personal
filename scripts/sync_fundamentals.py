#!/usr/bin/env python3
"""Refresh resumable Yahoo Finance trailing fundamentals for NSE symbols."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time
from zoneinfo import ZoneInfo

from sync_all_nse import CACHE, atomic_json, yahoo_tickers

FUNDAMENTALS_FILE = CACHE / "fundamentals.json"
RATIO_FIELDS = (
    "pe", "fwdPe", "pb", "ps", "evEbitda", "peg", "mktCapCr", "roe", "roa",
    "opMargin", "netMargin", "grossMargin", "de", "currRatio", "eps", "bvps",
    "divYield", "revGrowth", "earnGrowth", "beta", "insiderPct", "instPct",
)


def _finite_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _rounded(value, digits, *, positive=False, minimum=None, maximum=None):
    number = _finite_number(value)
    if number is None:
        return None
    if positive and number <= 0:
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return round(number, digits)


def _percent(value):
    number = _finite_number(value)
    if number is None:
        return None
    percent = number * 100
    return round(percent, 2) if math.isfinite(percent) else None


def _financial_sector(info):
    sector = str(info.get("sector") or "").strip().casefold()
    return sector == "financial services" or "bank" in sector


def extract_fundamentals(info):
    """Convert Yahoo's info mapping into finite, display-ready ratios."""
    if not isinstance(info, dict):
        return {field: None for field in RATIO_FIELDS}

    currency = str(info.get("currency") or info.get("financialCurrency") or "").strip().upper()
    market_cap = _finite_number(info.get("marketCap"))
    dividend_yield = _finite_number(info.get("dividendYield"))
    if dividend_yield is not None and 0 < dividend_yield < 1:
        dividend_yield *= 100

    peg = info.get("trailingPegRatio")
    if _finite_number(peg) is None:
        peg = info.get("pegRatio")

    return {
        "pe": _rounded(info.get("trailingPE"), 2, positive=True),
        "fwdPe": _rounded(info.get("forwardPE"), 2, positive=True),
        "pb": _rounded(info.get("priceToBook"), 2, positive=True),
        "ps": _rounded(info.get("priceToSalesTrailing12Months"), 2, positive=True),
        "evEbitda": _rounded(info.get("enterpriseToEbitda"), 2, positive=True),
        "peg": _rounded(peg, 2, positive=True),
        "mktCapCr": (
            round(market_cap / 10_000_000, 1)
            if currency == "INR" and market_cap is not None and market_cap > 0
            else None
        ),
        "roe": _percent(info.get("returnOnEquity")),
        "roa": _percent(info.get("returnOnAssets")),
        "opMargin": _percent(info.get("operatingMargins")),
        "netMargin": _percent(info.get("profitMargins")),
        "grossMargin": _percent(info.get("grossMargins")),
        "de": None if _financial_sector(info) else _rounded(
            _finite_number(info.get("debtToEquity")) / 100
            if _finite_number(info.get("debtToEquity")) is not None
            else None,
            2,
            minimum=0,
        ),
        "currRatio": _rounded(info.get("currentRatio"), 2, positive=True),
        "eps": _rounded(info.get("trailingEps"), 2),
        "bvps": _rounded(info.get("bookValue"), 2),
        "divYield": _rounded(dividend_yield, 2, minimum=0, maximum=25),
        "revGrowth": _percent(info.get("revenueGrowth")),
        "earnGrowth": _percent(info.get("earningsGrowth")),
        "beta": _rounded(info.get("beta"), 2),
        "insiderPct": _percent(info.get("heldPercentInsiders")),
        "instPct": _percent(info.get("heldPercentInstitutions")),
    }


def _is_rate_limit(error):
    return error.__class__.__name__ == "YFRateLimitError"


def _fetch_symbol_info(symbol, stock, ticker_factory):
    errors = []
    for ticker in yahoo_tickers(symbol, stock.get("board")):
        try:
            info = ticker_factory(ticker).info
        except Exception as error:
            if _is_rate_limit(error):
                raise
            errors.append(f"{ticker}: {error}")
            continue
        if isinstance(info, dict) and info:
            return info
    if errors:
        raise RuntimeError("; ".join(errors))
    return None


def _checked_at(entry):
    if not isinstance(entry, dict):
        return None
    checked = entry.get("checked")
    if not isinstance(checked, str):
        return None
    try:
        return datetime.fromisoformat(checked.replace("Z", "+00:00"))
    except ValueError:
        return None


def _is_fresh(entry, now, refresh_days):
    checked = _checked_at(entry)
    return checked is not None and (now.date() - checked.date()).days < refresh_days


def _load_cache(path):
    if not path.is_file():
        return {"as_of": None, "data": {}}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError(f"Invalid Yahoo fundamentals cache: {path}")
    data = {}
    for symbol, entry in payload["data"].items():
        if not isinstance(symbol, str) or not isinstance(entry, dict):
            continue
        clean_entry = {}
        if isinstance(entry.get("checked"), str):
            clean_entry["checked"] = entry["checked"]
        for field in RATIO_FIELDS:
            value = entry.get(field)
            if value is None or (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and _finite_number(value) is not None
            ):
                clean_entry[field] = value
        data[symbol] = clean_entry
    return {"as_of": payload.get("as_of"), "data": data}


def sync_fundamentals(
    catalogue,
    *,
    fetch_info,
    cache_path=FUNDAMENTALS_FILE,
    symbols=None,
    limit=None,
    max_minutes=8,
    refresh_days=7,
    workers=2,
    core_symbols=None,
    now=None,
):
    """Fetch stale symbols in bounded batches and atomically save each batch."""
    if not 1 <= workers <= 4:
        raise ValueError("workers must be between 1 and 4")
    if max_minutes < 1 or refresh_days < 0:
        raise ValueError("max_minutes must be positive and refresh_days cannot be negative")
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")

    now = now or datetime.now(ZoneInfo("Asia/Kolkata"))
    cache_path = Path(cache_path)
    cache = _load_cache(cache_path)
    data = cache["data"]
    requested = list(dict.fromkeys(symbol.upper() for symbol in (symbols or catalogue)))
    unknown = [symbol for symbol in requested if symbol not in catalogue]
    if unknown:
        raise ValueError(f"Symbols missing from NSE catalogue: {', '.join(unknown)}")

    core_symbols = set(core_symbols or ())
    fresh_symbols = {
        symbol for symbol in requested
        if _is_fresh(data.get(symbol), now, refresh_days)
    }
    candidates = [symbol for symbol in requested if symbol not in fresh_symbols]

    def schedule_key(symbol):
        checked = _checked_at(data.get(symbol))
        if symbol in core_symbols and checked is None:
            return 0, datetime.min.replace(tzinfo=timezone.utc), symbol
        if checked is None:
            return 1, datetime.min.replace(tzinfo=timezone.utc), symbol
        if checked.tzinfo is None:
            checked = checked.replace(tzinfo=timezone.utc)
        return 2, checked.astimezone(timezone.utc), symbol

    candidates.sort(key=schedule_key)
    if limit is not None:
        candidates = candidates[:limit]
    deadline = time.monotonic() + 60 * max_minutes
    summary = {
        "fetched": 0,
        "skipped_fresh": len(fresh_symbols),
        "empty": 0,
        "errors": 0,
        "rate_limited": False,
        "total_cached": len(data),
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for offset in range(0, len(candidates), workers):
            if time.monotonic() >= deadline:
                break
            batch = candidates[offset:offset + workers]
            futures = {
                pool.submit(fetch_info, symbol, catalogue[symbol]): symbol
                for symbol in batch
            }
            results = {}
            for future in as_completed(futures):
                symbol = futures[future]
                try:
                    results[symbol] = (future.result(), None)
                except Exception as error:
                    results[symbol] = (None, error)

            rate_limited = False
            checked_at = now.isoformat(timespec="seconds")
            for symbol in batch:
                info, error = results[symbol]
                if error is not None:
                    if _is_rate_limit(error):
                        summary["rate_limited"] = rate_limited = True
                        print(f"{symbol}: Yahoo Finance rate limit")
                    else:
                        summary["errors"] += 1
                        print(f"{symbol}: {error!s}")
                    continue
                ratios = extract_fundamentals(info)
                if info is None or not any(value is not None for value in ratios.values()):
                    summary["empty"] += 1
                    old_entry = data.get(symbol)
                    if isinstance(old_entry, dict):
                        old_entry["checked"] = checked_at
                    else:
                        data[symbol] = {"checked": checked_at}
                    continue
                previous = data.get(symbol)
                entry = dict(previous) if isinstance(previous, dict) else {}
                for field, value in ratios.items():
                    if value is not None or entry.get(field) is None:
                        entry[field] = value
                entry["checked"] = checked_at
                data[symbol] = entry
                summary["fetched"] += 1

            cache["as_of"] = now.date().isoformat()
            atomic_json(cache_path, cache)
            if rate_limited:
                break

    summary["total_cached"] = len(data)
    return summary


def _core_symbols():
    seed = Path("data/fundamentals.json")
    if not seed.is_file():
        return set()
    payload = json.loads(seed.read_text(encoding="utf-8"))
    entries = payload.get("data", {}) if isinstance(payload, dict) else {}
    return set(entries) if isinstance(entries, dict) else set()


def _write_step_summary(summary):
    path = os.getenv("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [
        "### Yahoo Finance fundamentals sync",
        "",
        f"- Fetched: **{summary['fetched']:,}**",
        f"- Skipped fresh: **{summary['skipped_fresh']:,}**",
        f"- Empty: **{summary['empty']:,}**",
        f"- Errors: **{summary['errors']:,}**",
        f"- Rate limited: **{'yes' if summary['rate_limited'] else 'no'}**",
        f"- Total cached: **{summary['total_cached']:,}**",
        "",
    ]
    with open(path, "a", encoding="utf-8") as stream:
        stream.write("\n".join(lines))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", help="Limit requests to NSE symbols")
    parser.add_argument("--limit", type=int, help="Maximum number of stale symbols to fetch")
    parser.add_argument("--max-minutes", type=int, default=8, help="Stop starting batches after this many minutes")
    parser.add_argument("--refresh-days", type=int, default=7, help="Skip symbols checked within this many days")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2, help="Parallel Yahoo requests, from 1 to 4")
    args = parser.parse_args(argv)
    if args.max_minutes < 1:
        parser.error("--max-minutes must be positive")
    if args.refresh_days < 0:
        parser.error("--refresh-days cannot be negative")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    catalogue_path = CACHE / "catalogue.json"
    if not catalogue_path.is_file():
        parser.error(f"NSE catalogue is missing: {catalogue_path}")
    catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
    if not isinstance(catalogue, dict):
        parser.error(f"Invalid NSE catalogue: {catalogue_path}")
    symbols = [symbol.upper() for symbol in args.symbols] if args.symbols else None
    if symbols:
        missing = [symbol for symbol in symbols if symbol not in catalogue]
        if missing:
            parser.error(f"{', '.join(missing)} do not appear in the NSE catalogue")

    try:
        import yfinance as yf
    except ImportError as error:
        parser.error(f"Install the NSE requirements before syncing fundamentals: {error}")

    def fetch_info(symbol, stock):
        return _fetch_symbol_info(symbol, stock, yf.Ticker)

    summary = sync_fundamentals(
        catalogue,
        fetch_info=fetch_info,
        symbols=symbols,
        limit=args.limit,
        max_minutes=args.max_minutes,
        refresh_days=args.refresh_days,
        workers=args.workers,
        core_symbols=_core_symbols(),
    )
    print(
        "Yahoo fundamentals: "
        f"fetched={summary['fetched']:,}, "
        f"skipped_fresh={summary['skipped_fresh']:,}, "
        f"empty={summary['empty']:,}, "
        f"errors={summary['errors']:,}, "
        f"rate_limited={'yes' if summary['rate_limited'] else 'no'}, "
        f"total_cached={summary['total_cached']:,}"
    )
    _write_step_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
