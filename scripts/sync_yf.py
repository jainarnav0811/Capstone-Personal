#!/usr/bin/env python3
"""Nifty 50 sync with Yahoo Finance history and the confirmed NSE daily close.
Setup once:  python -m pip install yfinance      Run (any time):  python sync_yf.py"""
import csv, io, json, os, sys, time, urllib.request, datetime as dt
from nse_final import MARKET_HOLIDAYS, refresh_final_snapshot
try:
    import yfinance as yf
except ImportError:
    sys.exit("Run this first:  python -m pip install yfinance")
FIXED_START = "2016-04-01"   # never change: anchors the history (~2,600+ sessions)
SOURCE = "NSE"; MIN_BARS = 2600
CSV_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv"
def jload(p, d): return json.load(open(p)) if os.path.exists(p) else d
def load_nifty():
    txt = None
    try:
        req = urllib.request.Request(CSV_URL, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.niftyindices.com/"})
        txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig", "replace")
    except Exception as e: print("Could not download the official list:", str(e)[:80])
    if (not txt or txt.lstrip().startswith("<")) and os.path.exists("data/nifty50.csv"):
        print("Using data/nifty50.csv"); txt = open("data/nifty50.csv", encoding="utf-8-sig").read()
    if not txt or txt.lstrip().startswith("<"):
        sys.exit("Could not get the Nifty 50 list. Open https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv in your browser, "
                 "save it as data/nifty50.csv in this folder, and run this again.")
    out = {}
    for r in csv.DictReader(io.StringIO(txt)):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if r.get("Symbol"): out[r["Symbol"]] = {"name": r["Company Name"], "industry": r["Industry"]}
    if len(out) < 45: sys.exit(f"Only {len(out)} stocks found in the list - something is wrong with the file.")
    return out
def get(tk, end):
    for _ in range(3):
        try:
            df = yf.Ticker(tk).history(start=FIXED_START, end=end, interval="1d", auto_adjust=False, timeout=12)
            bars = []
            for ts, r in df.iterrows():
                if any(x != x for x in (r["Open"], r["High"], r["Low"], r["Close"])): continue
                bars.append({"date": ts.strftime("%Y-%m-%d"), "o": round(float(r["Open"]), 2), "h": round(float(r["High"]), 2),
                             "l": round(float(r["Low"]), 2), "c": round(float(r["Close"]), 2), "v": int(r["Volume"] or 0)})
            if bars: return bars
        except Exception as e: print("   retry", tk, str(e)[:60])
        time.sleep(2)
    return []
def fund(tk):
    try:
        i = yf.Ticker(tk).info
        pe, roe, de = i.get("trailingPE"), i.get("returnOnEquity"), i.get("debtToEquity")
        return {"pe": round(pe, 1) if pe else None, "roe": round(roe * 100, 1) if roe is not None else None,
                "de": round(de / 100, 2) if de is not None else None}
    except Exception: return None
if os.path.exists("data/prices.json") and (not os.path.exists("data/source.txt") or open("data/source.txt").read().strip() != SOURCE):
    sys.exit("Old data from a different source found. Delete the 'data' folder, then run this again.")
os.makedirs("data", exist_ok=True)
uni = jload("data/universe.json", {})
try:
    fresh = load_nifty()
except SystemExit as e:
    if not uni: raise
    print("Could not refresh the Nifty list, using the saved one.", str(e)[:60]); fresh = {}
for k, v in fresh.items(): uni.setdefault(k, v)      # symbols are never removed once added
json.dump(uni, open("data/universe.json", "w"), indent=0)
old = jload("data/prices.json", {})
final = refresh_final_snapshot(wait_for_today=os.environ.get("NSE_WAIT_FOR_FINAL") == "1")
final_date = final["date"]
confirmed_day = dt.date.fromisoformat(final_date)
recent_start = (confirmed_day - dt.timedelta(days=14)).isoformat()
fundo = {k: v for k, v in jload("data/fundamentals.json", {}).get("data", {}).items() if isinstance(v, dict) and "pe" in v}   # keep only real stock entries
recent_sessions = {
    day.isoformat() for day in (confirmed_day - dt.timedelta(days=n) for n in range(1, 15))
    if day.weekday() < 5 and day.isoformat() not in MARKET_HOLIDAYS
}
out, short = {}, []
for n, (sym, meta) in enumerate(uni.items(), 1):
    tk = sym + ".NS"
    recent = {row["date"] for row in old.get(sym, [])}
    best = [] if recent_sessions <= recent and sym in final["bars"] else get(tk, final_date)
    kept = {b["date"]: b for b in old.get(sym, []) if b["date"] < final_date}
    for b in best:
        if b["date"] < final_date and (b["date"] >= recent_start or b["date"] not in kept):
            kept[b["date"]] = b
    if bar := final["bars"].get(sym):
        kept[final_date] = dict(zip(("date", "o", "h", "l", "c", "v"), (final_date, *bar)))
    added = len(kept.keys() - {bar["date"] for bar in old.get(sym, [])})
    out[sym] = [kept[d] for d in sorted(kept)]
    f = fund(tk)
    if f: fundo[sym] = f
    v = out[sym]; flag = "" if len(v) >= MIN_BARS else "  <-- newer listing, will use the data it has"
    if flag: short.append(sym)
    print(f"[{n}/{len(uni)}] {sym}: {len(v)} bars (+{added}) {v[0]['date'] if v else '-'} -> {v[-1]['date'] if v else 'NONE'}{flag}")
    time.sleep(0.3)
json.dump(out, open("data/prices.json", "w")); open("data/source.txt", "w").write(SOURCE)
json.dump({"as_of": dt.date.today().isoformat(), "data": fundo}, open("data/fundamentals.json", "w"))
ok = len(uni) - len(short)
print(f"saved. {ok} stocks have full history." + (f" Newer listings (included with the data they have): {short}" if short else " All good."))
