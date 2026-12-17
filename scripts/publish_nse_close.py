"""Build the small confirmed-close snapshot served independently of GitHub Pages."""

import argparse
import json
from datetime import datetime, time, timedelta
from pathlib import Path

from nse_final import EXCHANGE_TIME, MARKET_HOLIDAYS, fetch_report, load_snapshot
from sync_all_nse import LISTINGS, SEED_LISTINGS, read_listing


def latest_session(day):
    while day.weekday() >= 5 or day.isoformat() in MARKET_HOLIDAYS:
        day -= timedelta(days=1)
    return day


def snapshot(current, previous):
    catalogue = {}
    for filename, board, series, _ in reversed(LISTINGS):
        source = (SEED_LISTINGS / filename).read_text(encoding="utf-8-sig")
        catalogue.update(read_listing(source, board, series))
    sectors = json.loads(Path("data/heatmap-sectors.json").read_text(encoding="utf-8"))
    rows = []
    for symbol, listing in sorted(catalogue.items()):
        if listing["listed"] > current["date"]:
            continue
        close = current["bars"].get(symbol)
        prior = previous["bars"].get(symbol) if listing["listed"] <= previous["date"] else None
        rows.append([symbol, listing["name"], sectors.get(symbol, "Sector unclassified"),
                     close[3] if close else None, prior[3] if prior else None,
                     close[4] if close else None])
    if sum(row[3] is not None for row in rows) < 1000:
        raise ValueError("Too few NSE listings matched the confirmed close.")
    return {"date": current["date"], "previous": previous["date"], "stocks": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed-previous", type=Path)
    args = parser.parse_args()
    saved = load_snapshot()
    if args.seed_previous:
        previous = json.loads(args.seed_previous.read_text(encoding="utf-8-sig"))
        current = saved
    else:
        now = datetime.now(EXCHANGE_TIME)
        target = latest_session(now.date() - timedelta(days=now.time() < time(15, 30)))
        published_path = args.output / "nse-close.json"
        published = json.loads(published_path.read_text(encoding="ascii")) if published_path.exists() else {}
        if published.get("date", "") >= target.isoformat():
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
    data = snapshot(current, previous)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, payload in (("nse-close.json", data), ("final-session.json", current)):
        path = args.output / name
        path.write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n", encoding="ascii")
    print(f"Ready to publish NSE close {data['date']} for {len(data['stocks']):,} listings.")


if __name__ == "__main__":
    main()
