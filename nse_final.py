"""Read the latest final NSE equity bhavcopy and keep a validated local copy."""

import csv
from datetime import datetime, time, timedelta
import io
import json
import math
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

SNAPSHOT_FILE = Path("data/final-session.json")
EXCHANGE_TIME = ZoneInfo("Asia/Kolkata")
FINAL_CHECK_TIME = time(17)
EQUITY_SERIES = ("EQ", "BE", "BZ", "SM", "ST", "SZ")
PRICE_FIELDS = ("OpnPric", "HghPric", "LwPric", "ClsPric")


def parse_report(payload, session):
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
                symbol, series = row["TckrSymb"], row["SctySrs"]
                if not symbol or series not in EQUITY_SERIES:
                    continue
                prices = [float(row[field] or 0) for field in PRICE_FIELDS]
                volume = int(row["TtlTradgVol"] or 0)
                if volume > 0 and all(math.isfinite(price) and price > 0 for price in prices):
                    candidates = by_symbol.setdefault(symbol, {})
                    candidates[series] = [*prices, volume]
    if len(by_symbol) < 1000:
        raise ValueError("The NSE final report has too few traded equity symbols.")
    bars = {symbol: next(rows[series] for series in EQUITY_SERIES if series in rows)
            for symbol, rows in by_symbol.items()}
    return {"date": session, "bars": bars}


def fetch_report(day):
    session = day.isoformat()
    filename = f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    failures = []
    for host in ("nsearchives.nseindia.com", "archives.nseindia.com"):
        url = f"https://{host}/content/cm/{filename}"
        request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nseindia.com/"})
        try:
            with urlopen(request, timeout=12) as response:
                return parse_report(response.read(), session)
        except HTTPError as error:
            if error.code != 404:
                failures.append(f"HTTP {error.code} from {host}")
        except (OSError, ValueError, BadZipFile) as error:
            failures.append(f"{host}: {error}")
    if failures:
        raise RuntimeError("; ".join(failures))
    return None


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


def refresh_final_snapshot(now=None):
    now = now or datetime.now(EXCHANGE_TIME)
    candidate = now.date() if now.time() >= FINAL_CHECK_TIME else now.date() - timedelta(days=1)
    saved = load_snapshot()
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
            SNAPSHOT_FILE.parent.mkdir(parents=True, exist_ok=True)
            pending = SNAPSHOT_FILE.with_suffix(".tmp")
            pending.write_text(json.dumps(latest, separators=(",", ":")), encoding="utf-8")
            pending.replace(SNAPSHOT_FILE)
            print(f"NSE final session: {latest['date']} ({len(latest['bars']):,} traded equities)")
            return latest
    raise RuntimeError("No confirmed NSE final report was available for the past eight days.")
