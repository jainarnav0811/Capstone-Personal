"""Check the published close before a scheduled build, at the 7 p.m. deadline, and after deployment."""

import argparse
from datetime import datetime, time
import json
import os
from pathlib import Path
import sys
from time import sleep, time_ns
from urllib.request import Request, urlopen

from nse_final import (
    EXCHANGE_TIME,
    fetch_report,
    latest_expected_session,
    load_snapshot,
    save_snapshot,
)

DEFAULT_CLOSE_API_URL = (
    "https://raw.githubusercontent.com/jainarnav0811/SmartInvest-Capstone/nse-close-data/nse-close.json"
)
ALERT_TIME = time(19, 0)


def read_published_close(filename="latest-close.json"):
    site = os.environ["SMARTINVEST_PAGES_URL"].rstrip("/")
    request = Request(
        f"{site}/{filename}?check={time_ns()}",
        headers={"Cache-Control": "no-cache", "Accept": "application/json"},
    )
    with urlopen(request, timeout=12) as response:
        snapshot = json.load(response)
    expected_type = list if filename == "heatmap.json" else dict
    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get("date"), str)
            or not isinstance(snapshot.get("stocks"), expected_type) or not snapshot["stocks"]):
        raise ValueError("Pages did not serve a complete close snapshot.")
    return snapshot


def read_close_api(snapshot_path=None):
    if snapshot_path is not None:
        path = Path(snapshot_path)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError("Local close API snapshot is missing or empty.")
        snapshot = json.loads(path.read_text(encoding="ascii"))
    else:
        url = os.environ.get("SMARTINVEST_CLOSE_API_URL", DEFAULT_CLOSE_API_URL)
        separator = "&" if "?" in url else "?"
        request = Request(
            f"{url}{separator}check={time_ns()}",
            headers={"Cache-Control": "no-cache", "Accept": "application/json"},
        )
        with urlopen(request, timeout=12) as response:
            snapshot = json.load(response)
    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get("date"), str)
            or not isinstance(snapshot.get("stocks"), list) or not snapshot["stocks"]):
        raise ValueError("Close API did not serve a complete close snapshot.")
    return snapshot


def reconcile(api, pages, heatmap):
    """Every freshly traded listing must have the same dated quote on both Pages surfaces."""
    if api["date"] != pages["date"] or api["date"] != heatmap["date"]:
        return ["session mismatch"]
    prices = pages["stocks"]
    heat = {row[0]: row for row in heatmap["stocks"]}
    if len(heat) != len(heatmap["stocks"]):
        return ["duplicate heatmap symbol"]
    errors = []
    seen = set()
    for row in api["stocks"]:
        symbol = row[0]
        if symbol in seen or symbol not in heat or len(row) < 7:
            errors.append(symbol)
        elif row[6] == api["date"]:
            current = prices.get(symbol)
            item = heat[symbol]
            if (not isinstance(current, list) or current[:2] != [api["date"], row[3]]
                    or len(item) < 6 or (item[3], item[5]) != (row[3], row[5])):
                errors.append(symbol)
        seen.add(symbol)
    return errors


def _probe_feed(label, reader):
    try:
        snapshot = reader()
        return {"snapshot": snapshot, "label": label, "date": snapshot["date"], "count": len(snapshot["stocks"]), "error": None}
    except (OSError, ValueError, KeyError) as error:
        return {"label": label, "date": None, "count": 0, "error": str(error)}


def evaluate_deadline(now, api_snapshot_path=None, alert_time=ALERT_TIME):
    expected_day = latest_expected_session(now)
    expected = expected_day.isoformat()
    deadline_passed = (
        now.date() > expected_day
        or (now.date() == expected_day and now.time() >= alert_time)
    )
    feeds = {
        "api": _probe_feed("Close API (ticker & live heatmap)", lambda: read_close_api(api_snapshot_path)),
        "pages": _probe_feed("Pages latest-close (Trade/Replay build)", lambda: read_published_close("latest-close.json")),
        "heatmap": _probe_feed("Pages heatmap", lambda: read_published_close("heatmap.json")),
    }
    pages_date = feeds["pages"]["date"]
    heatmap_date = feeds["heatmap"]["date"]
    all_current = (
        all(feed["date"] and feed["date"] >= expected for feed in feeds.values())
        and pages_date == heatmap_date
    )
    if all_current and feeds["api"]["snapshot"].get("listingSource"):
        mismatch = reconcile(*(feeds[k]["snapshot"] for k in ("api", "pages", "heatmap")))
        if mismatch:
            all_current = False
            feeds["pages"]["error"] = f"Reconciliation failed ({len(mismatch)}): " + ", ".join(mismatch[:20])
    if all_current:
        state = "ok"
    elif deadline_passed:
        state = "stale"
    else:
        state = "pending"
    parts = [f"{key}={feed['date'] or 'error'}" for key, feed in feeds.items()]
    marker = f"<!-- nse-deadline-alert:{expected}:{'|'.join(parts)} -->"
    lines = [
        f"Expected NSE closing session: **{expected}** (checked at {now.strftime('%Y-%m-%d %H:%M IST')}).",
        "",
        "| Surface | Live Date | Rows | Status |",
        "| --- | --- | --- | --- |",
    ]
    for key, feed in feeds.items():
        if feed["error"]:
            status = f"Error: {feed['error']}"
            date_cell = "unreadable"
        elif feed["date"] < expected:
            status = "Stale"
            date_cell = feed["date"]
        elif key in ("pages", "heatmap") and pages_date != heatmap_date:
            status = "Date mismatch between Pages close and heatmap"
            date_cell = feed["date"]
        else:
            status = "Current"
            date_cell = feed["date"]
        lines.append(f"| {feed['label']} | `{date_cell}` | {feed['count']} | {status} |")
    return {
        "expected_date": expected,
        "deadline_passed": deadline_passed,
        "all_current": all_current,
        "stale": state == "stale",
        "state": state,
        "marker": marker,
        "report": "\n".join(lines) + "\n",
    }


def should_publish(now):
    return should_publish_date(latest_expected_session(now).isoformat())


def should_publish_date(day, api=None):
    try:
        live = read_published_close()
        heatmap = read_published_close("heatmap.json")
    except (OSError, ValueError) as error:
        print(f"Could not verify the existing live close. Proceeding with the sync: {error}")
        return True
    if live["date"] >= day and heatmap["date"] == live["date"]:
        if api and live["date"] == day:
            missing = reconcile(api, live, heatmap)
            if missing:
                print(f"::warning::Rebuilding {len(missing)} discrepancies: {missing[:20]}")
                return True
        print(f"Already live: NSE close for {live['date']} ({len(live['stocks']):,} symbols).")
        return False
    print(f"Pages still shows {live['date']}. Checking NSE for the {day} close.")
    return True


def check_feed(path, seed=False):
    if not path.is_file():
        print("No confirmed NSE feed is available yet.")
        return False
    snapshot = json.loads(path.read_text(encoding="ascii"))
    api_path = path.with_name("nse-close.json")
    api = read_close_api(api_path) if api_path.is_file() else None
    publish = should_publish_date(snapshot["date"], api)
    if publish and seed:
        saved = load_snapshot()
        if not saved or saved["date"] < snapshot["date"]:
            save_snapshot(snapshot)
    return publish


def poll_nse_close(now):
    day = latest_expected_session(now)
    saved = load_snapshot()
    if saved and saved["date"] >= day.isoformat():
        print(f"NSE close already verified locally for {saved['date']}.")
        return True
    try:
        snapshot = fetch_report(day)
    except RuntimeError as error:
        print(f"NSE final report for {day} is not ready: {error}.")
        return False
    if not snapshot:
        print(f"NSE final report for {day} has not been published yet.")
        return False
    save_snapshot(snapshot)
    return True


def verify_deployment(expected, expected_heatmap, attempts=12, interval=10):
    for attempt in range(attempts):
        try:
            live = read_published_close()
            if live == expected and read_published_close("heatmap.json") == expected_heatmap:
                print(f"Verified {live['date']} closing prices and the heatmap live.")
                return
            print(f"Pages snapshot does not yet match the build for {expected['date']}.")
        except (OSError, ValueError) as error:
            print(f"Could not read the live close yet: {error}")
        if attempt + 1 < attempts:
            sleep(interval)
    raise RuntimeError("Pages did not serve the expected NSE close file within the verification window.")


def _write_outputs(pairs):
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with Path(output_path).open("a", encoding="utf-8") as output:
        for key, value in pairs.items():
            print(f"{key}={value}", file=output)


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        publish = should_publish(datetime.now(EXCHANGE_TIME))
        _write_outputs({"publish": str(publish).lower()})
    elif len(sys.argv) in (3, 4) and sys.argv[1] == "check-feed":
        publish = check_feed(Path(sys.argv[2]), seed=sys.argv[3:] == ["--seed"])
        _write_outputs({"publish": str(publish).lower()})
    elif sys.argv[1:] == ["poll"]:
        ready = poll_nse_close(datetime.now(EXCHANGE_TIME))
        _write_outputs({"ready": str(ready).lower()})
    elif sys.argv[1:] == ["verify"]:
        with Path("site/latest-close.json").open(encoding="utf-8") as built:
            heatmap = json.loads(Path("site/heatmap.json").read_text(encoding="ascii"))
            verify_deployment(json.load(built), heatmap)
    elif sys.argv[1:2] == ["deadline"]:
        parser = argparse.ArgumentParser()
        parser.add_argument("deadline")
        parser.add_argument("--api-snapshot", type=Path)
        parser.add_argument("--report-file", type=Path)
        args = parser.parse_args()
        result = evaluate_deadline(datetime.now(EXCHANGE_TIME), api_snapshot_path=args.api_snapshot)
        print(result["report"])
        print(f"Deadline state: {result['state']} ({result['marker']})")
        if args.report_file:
            args.report_file.parent.mkdir(parents=True, exist_ok=True)
            args.report_file.write_text(result["report"], encoding="utf-8")
        _write_outputs({
            "expected_date": result["expected_date"],
            "state": result["state"],
            "stale": str(result["stale"]).lower(),
            "all_current": str(result["all_current"]).lower(),
            "marker": result["marker"],
        })
    else:
        sys.exit("Usage: python verify_nse_publish.py check|check-feed PATH [--seed]|poll|verify|deadline [--api-snapshot PATH] [--report-file PATH]")
