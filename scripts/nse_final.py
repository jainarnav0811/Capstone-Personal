"""Read the latest final NSE equity bhavcopy and keep a validated local copy."""

import csv
from datetime import datetime, time, timedelta
import io
import json
import math
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

SNAPSHOT_FILE = Path("data/final-session.json")
EXCHANGE_TIME = ZoneInfo("Asia/Kolkata")
FINAL_CHECK_TIME = time(16, 30)
# NSE capital-market holiday circular 71775.
MARKET_HOLIDAYS = frozenset({
    "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
    "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14",
    "2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25",
})
EQUITY_SERIES = ("EQ", "BE", "BZ", "SM", "ST", "SZ")
PRICE_FIELDS = ("OpnPric", "HghPric", "LwPric", "ClsPric")
MIN_EQUITY_SYMBOLS = 1000


def _parse_report_rows(payload, session, validate_ohlc):
    with ZipFile(io.BytesIO(payload)) as archive:
        files = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(files) != 1:
            raise ValueError("Expected one CSV in the NSE final report.")
        with archive.open(files[0]) as stream:
            reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))
            fields = {"TradDt", "TckrSymb", "SctySrs", "TtlTradgVol", *PRICE_FIELDS}
            if not fields.issubset(reader.fieldnames or []):
                raise ValueError("Unexpected NSE final report columns.")
            by_symbol = {}
            for row in reader:
                if row["TradDt"] != session:
                    raise ValueError("The NSE report contains a different trading date.")
                if validate_ohlc:
                    symbol, series = row["TckrSymb"].strip().upper(), row["SctySrs"].strip().upper()
                else:
                    symbol, series = row["TckrSymb"], row["SctySrs"]
                if not symbol or series not in EQUITY_SERIES:
                    continue
                if validate_ohlc and "FinInstrmTp" in reader.fieldnames and row["FinInstrmTp"] != "STK":
                    continue
                prices = [float(row[field] or 0) for field in PRICE_FIELDS]
                volume = int(row["TtlTradgVol"] or 0)
                if volume < 0 and validate_ohlc:
                    raise ValueError(f"Invalid NSE volume for {symbol} on {session}.")
                if volume <= 0:
                    continue
                if not all(math.isfinite(price) and price > 0 for price in prices):
                    if validate_ohlc:
                        raise ValueError(f"Invalid NSE prices for {symbol} on {session}.")
                    continue
                opening, high, low, close = prices
                if validate_ohlc and not (low <= min(opening, close) <= max(opening, close) <= high):
                    raise ValueError(f"Invalid NSE OHLC range for {symbol} on {session}.")
                candidates = by_symbol.setdefault(symbol, {})
                bar = [*prices, volume]
                if validate_ohlc and series in candidates and candidates[series] != bar:
                    raise ValueError(f"Conflicting NSE rows for {symbol}/{series} on {session}.")
                candidates[series] = bar
    if len(by_symbol) < MIN_EQUITY_SYMBOLS:
        raise ValueError("The NSE final report has too few traded equity symbols.")
    return by_symbol


def parse_report(payload, session):
    by_symbol = _parse_report_rows(payload, session, validate_ohlc=False)
    bars = {symbol: next(rows[series] for series in EQUITY_SERIES if series in rows)
            for symbol, rows in by_symbol.items()}
    return {"date": session, "bars": bars}


def parse_report_by_series(payload, session):
    by_symbol = _parse_report_rows(payload, session, validate_ohlc=True)
    bars = {
        (symbol, series): bar
        for symbol, rows in by_symbol.items()
        for series, bar in rows.items()
    }
    return {"date": session, "bars": bars}


def _fetch_report(day, parser):
    session = day.isoformat()
    filename = f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    failures = []
    for host in ("nsearchives.nseindia.com", "archives.nseindia.com"):
        url = f"https://{host}/content/cm/{filename}"
        request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"})
        try:
            with urlopen(request, timeout=12) as response:
                return parser(response.read(), session)
        except HTTPError as error:
            if error.code != 404:
                failures.append(f"HTTP {error.code} from {host}")
        except (OSError, ValueError, BadZipFile) as error:
            failures.append(f"{host}: {error}")
    if failures:
        raise RuntimeError("; ".join(failures))
    return None


def fetch_report(day):
    return _fetch_report(day, parse_report)


def fetch_report_by_series(day):
    return _fetch_report(day, parse_report_by_series)


def load_snapshot():
    if not SNAPSHOT_FILE.is_file():
        return None
    return json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))


def reconcile_bar_history(prices, snapshot):
    date = snapshot["date"]
    confirmed = snapshot["bars"]
    for symbol, history in prices.items():
        retained = [row for row in history if row["date"] < date]
        if symbol in confirmed:
            retained.append(dict(zip(("date", "o", "h", "l", "c", "v"), (date, *confirmed[symbol]))))
        prices[symbol] = retained
    return prices


def save_snapshot(snapshot):
    SNAPSHOT_FILE.parent.mkdir(parents=True, exist_ok=True)
    pending = SNAPSHOT_FILE.with_suffix(".tmp")
    pending.write_text(json.dumps(snapshot, separators=(",", ":")), encoding="utf-8")
    pending.replace(SNAPSHOT_FILE)
    print(f"NSE final session: {snapshot['date']} ({len(snapshot['bars']):,} traded equities)")
    return snapshot


def wait_for_final_snapshot(day, timeout=60 * 60, retry_interval=120):
    deadline = monotonic() + timeout
    while True:
        try:
            latest = fetch_report(day)
        except RuntimeError as error:
            print(f"NSE final report for {day} could not be fetched: {error}.", flush=True)
        else:
            if latest:
                return save_snapshot(latest)
            print(f"NSE final report for {day} is not published yet.", flush=True)
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise RuntimeError(f"NSE did not provide a verified final report for {day} within the sync window.")
        sleep(min(retry_interval, remaining))


def refresh_final_snapshot(now=None, wait_for_today=False):
    now = now or datetime.now(EXCHANGE_TIME)
    candidate = now.date() if now.time() >= FINAL_CHECK_TIME else now.date() - timedelta(days=1)
    saved = load_snapshot()
    if (wait_for_today and candidate == now.date() and candidate.weekday() < 5
            and candidate.isoformat() not in MARKET_HOLIDAYS):
        if saved and saved["date"] == candidate.isoformat():
            return saved
        return wait_for_final_snapshot(candidate)
    if wait_for_today and candidate.isoformat() in MARKET_HOLIDAYS:
        candidate -= timedelta(days=1)
    for offset in range(8):
        day = candidate - timedelta(days=offset)
        if saved and day.isoformat() <= saved["date"]:
            print(f"NSE final session: {saved['date']} (saved)")
            return saved
        try:
            latest = fetch_report(day)
        except RuntimeError as error:
            if not saved:
                raise RuntimeError(f"No confirmed NSE close available for {day}: {error}") from error
            print(f"Could not refresh NSE final data for {day}: {error}. Keeping {saved['date']}.")
            return saved
        if latest:
            return save_snapshot(latest)
    raise RuntimeError("No confirmed NSE final report was available for the past eight days.")
