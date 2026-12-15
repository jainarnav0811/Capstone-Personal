"""Check the published close before a scheduled build and after deployment."""

from datetime import datetime
import json
import os
from pathlib import Path
import sys
from time import sleep, time_ns
from urllib.request import Request, urlopen

from nse_final import EXCHANGE_TIME, FINAL_CHECK_TIME, MARKET_HOLIDAYS


def read_published_close():
    site = os.environ["SMARTINVEST_PAGES_URL"].rstrip("/")
    request = Request(
        f"{site}/latest-close.json?check={time_ns()}",
        headers={"Cache-Control": "no-cache", "Accept": "application/json"},
    )
    with urlopen(request, timeout=12) as response:
        snapshot = json.load(response)
    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get("date"), str)
            or not isinstance(snapshot.get("stocks"), dict) or not snapshot["stocks"]):
        raise ValueError("Pages did not serve a complete close snapshot.")
    return snapshot


def should_publish(now):
    day = now.date().isoformat()
    if now.weekday() >= 5 or day in MARKET_HOLIDAYS or now.time() < FINAL_CHECK_TIME:
        print(f"No regular post-close refresh is due at {now.isoformat()}.")
        return False
    try:
        live = read_published_close()
    except (OSError, ValueError) as error:
        print(f"Could not verify the existing live close. Proceeding with the sync: {error}")
        return True
    if live["date"] >= day:
        print(f"Already live: NSE close for {live['date']} ({len(live['stocks']):,} symbols).")
        return False
    print(f"Pages still shows {live['date']}. Checking NSE for the {day} close.")
    return True


def verify_deployment(expected, attempts=12, interval=10):
    for attempt in range(attempts):
        try:
            live = read_published_close()
            if live == expected:
                print(f"Verified {live['date']} closing prices live for {len(live['stocks']):,} symbols.")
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
    elif sys.argv[1:] == ["verify"]:
        with Path("site/latest-close.json").open(encoding="utf-8") as built:
            verify_deployment(json.load(built))
    else:
        sys.exit("Usage: python verify_nse_publish.py check|verify")
