"""Check the published close before a scheduled build and after deployment."""

from datetime import datetime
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


def should_publish(now):
    day = latest_expected_session(now).isoformat()
    try:
        live = read_published_close()
        heatmap = read_published_close("heatmap.json")
    except (OSError, ValueError) as error:
        print(f"Could not verify the existing live close. Proceeding with the sync: {error}")
        return True
    if live["date"] >= day and heatmap["date"] == live["date"]:
        print(f"Already live: NSE close for {live['date']} ({len(live['stocks']):,} symbols).")
        return False
    print(f"Pages still shows {live['date']}. Checking NSE for the {day} close.")
    return True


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


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        publish = should_publish(datetime.now(EXCHANGE_TIME))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print("publish=" + str(publish).lower(), file=output)
    elif sys.argv[1:] == ["poll"]:
        ready = poll_nse_close(datetime.now(EXCHANGE_TIME))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            print("ready=" + str(ready).lower(), file=output)
    elif sys.argv[1:] == ["verify"]:
        with Path("site/latest-close.json").open(encoding="utf-8") as built:
            heatmap = json.loads(Path("site/heatmap.json").read_text(encoding="ascii"))
            verify_deployment(json.load(built), heatmap)
    else:
        sys.exit("Usage: python verify_nse_publish.py check|poll|verify")
