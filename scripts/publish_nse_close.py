"""Build the small confirmed-close snapshot served independently of GitHub Pages."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from nse_final import EXCHANGE_TIME, FINAL_CHECK_TIME, MARKET_HOLIDAYS, fetch_report, load_snapshot
from sync_all_nse import CACHE, LISTINGS, SEED_LISTINGS, load_listings, read_listing
from nse_research import listings as verified_listings


def latest_session(day):
    while day.weekday() >= 5 or day.isoformat() in MARKET_HOLIDAYS:
        day -= timedelta(days=1)
    return day


def seed_catalogue():
    catalogue = {}
    for filename, board, series, _ in reversed(LISTINGS):
        source = (SEED_LISTINGS / filename).read_text(encoding="utf-8-sig")
        catalogue.update(read_listing(source, board, series))
    return catalogue


def snapshot(current, previous, published=None, catalogue=None):
    if catalogue is None:
        catalogue = seed_catalogue()
    sectors = json.loads(Path("data/heatmap-sectors.json").read_text(encoding="utf-8"))
    published = published or {}
    last_rows = {row[0]: row for row in published.get("stocks", [])}
    rows = []
    updated = carried = unavailable = 0
    for symbol, listing in sorted(catalogue.items()):
        if listing["listed"] > current["date"]:
            continue
        close = current["bars"].get(symbol)
        prior = previous["bars"].get(symbol) if listing["listed"] <= previous["date"] else None
        last = last_rows.get(symbol)
        last_date = (last[6] if len(last) > 6 else published.get("date")) if last else None
        price, price_date = None, None
        if close:
            price, price_date = close[3], current["date"]
            updated += 1
        elif last and last[3] and last_date and listing["listed"] <= last_date < current["date"] and (
                not prior or last_date >= previous["date"]):
            price, price_date = last[3], last_date
            carried += 1
        elif prior:
            price, price_date = prior[3], previous["date"]
            carried += 1
        else:
            unavailable += 1
        rows.append([symbol, listing["name"], sectors.get(symbol, "Sector unclassified"),
                     price, prior[3] if prior else None, close[4] if close else None, price_date])
    if updated < 1000:
        raise ValueError("Too few NSE listings matched the confirmed close.")
    return {"date": current["date"], "previous": previous["date"], "stocks": rows,
            "coverage": {"updated": updated, "carried": carried, "unavailable": unavailable}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed-previous", type=Path)
    args = parser.parse_args()
    saved = load_snapshot()
    published_path = args.output / "nse-close.json"
    published = json.loads(published_path.read_text(encoding="ascii")) if published_path.exists() else {}
    if args.seed_previous:
        previous = json.loads(args.seed_previous.read_text(encoding="utf-8-sig"))
        current = saved
    else:
        now = datetime.now(EXCHANGE_TIME)
        target = latest_session(now.date() - timedelta(days=now.time() < FINAL_CHECK_TIME))
        if published.get("date", "") > target.isoformat() or (
                published.get("date") == target.isoformat() and published.get("listingSource") == "NSE"):
            print(f"Already published: {published['date']}")
            return
        current = saved if saved and saved["date"] == target.isoformat() else fetch_report(target)
        if not current:
            print(f"NSE final report for {target} is pending. The previous snapshot stays available.")
            return
        prior_day = latest_session(target - timedelta(days=1))
        reports = [saved]
        last_report = args.output / "final-session.json"
        if last_report.exists():
            reports.append(json.loads(last_report.read_text(encoding="ascii")))
        previous = next((r for r in reports if r and r["date"] == prior_day.isoformat()), None)
        if previous is None:
            previous = fetch_report(prior_day)
    if not current or not previous or previous["date"] >= current["date"]:
        raise RuntimeError("Two verified NSE closing sessions are needed for the heatmap.")
    CACHE.mkdir(exist_ok=True)
    stale = []
    catalogue = load_listings(False, stale)
    if set(verified_listings(CACHE)) != set(catalogue):
        raise ValueError("Inconsistent NSE listing identities")
    data = snapshot(current, previous, published, catalogue)
    data["listingSource"] = "fallback" if stale else "NSE"
    if stale:
        print("::warning::Using saved listings for " + ", ".join(stale) + ". Will retry next poll.")
    args.output.mkdir(parents=True, exist_ok=True)
    for name, payload in (("nse-close.json", data), ("final-session.json", current)):
        path = args.output / name
        path.write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n", encoding="ascii")
    coverage = data["coverage"]
    print(f"NSE {data['date']}: {coverage['updated']:,} updated, "
          f"{coverage['carried']:,} carried forward, {coverage['unavailable']:,} unavailable.")


if __name__ == "__main__":
    main()
