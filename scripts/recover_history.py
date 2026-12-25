"""Run incremental history maintenance separately from the close publisher."""
from datetime import datetime, timedelta
import json
import os
import sys

from nse_final import EXCHANGE_TIME, latest_expected_session
from sync_all_nse import CACHE, atomic_json, main as sync

DELAYS = (15, 30, 60)


def plan(previous, day, now, scheduled):
    if not scheduled or previous.get("date") != day:
        return 0
    attempt = previous["attempt"]
    if previous["status"] == "complete" or attempt > len(DELAYS):
        return None
    return attempt if now >= datetime.fromisoformat(previous["after"]) else None


def record(code, attempt, day, now):
    if code not in (0, 2, 3):
        raise RuntimeError(f"History update failed with status {code}")
    status = {0: "complete", 2: "rate-limited", 3: "time-budget"}[code]
    delay = DELAYS[min(attempt, len(DELAYS)-1)]
    return {"date": day, "status": status, "attempt": attempt + 1,
            "after": (now + timedelta(minutes=delay)).isoformat()}


def output(key, value):
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            print(f"{key}={value}", file=stream)


def main():
    now = datetime.now(EXCHANGE_TIME)
    day = latest_expected_session(now).isoformat()
    path = CACHE / "recovery.json"
    prev = json.loads(path.read_text()) if path.exists() else {}
    attempt = plan(prev, day, now, os.getenv("GITHUB_EVENT_NAME") == "schedule")
    if attempt is None:
        print("No recovery due for", day)
        output("skip", "true")
        return
    workers = 1 if attempt else 2
    sys.argv = ["sync_all_nse.py", "--nse-first", "--workers", str(workers), "--max-minutes", "25"]
    code = sync()
    if code == 4:
        output("skip", "true")
        return
    state = record(code, attempt, day, datetime.now(EXCHANGE_TIME))
    atomic_json(path, state)
    if code:
        if attempt >= len(DELAYS):
            raise RuntimeError(f"History recovery exhausted for {day}: {state['status']}")
        output("partial", "true")
        print(f"::warning::History {state['status']}. Saved progress. Next eligible retry after {state['after']}.")
    else:
        print(f"History sweep complete for {day}. See unresolved.json for remaining ticker gaps.")


if __name__ == "__main__":
    main()
