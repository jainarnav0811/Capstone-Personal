#!/usr/bin/env python3
"""Bake data/*.json into SmartInvest.template.html -> SmartInvest.html"""
import json, sys, math, colorsys, datetime as dt
MIN_BARS = 300   # stocks with at least this many sessions are included, even if listed recently
prices = json.load(open("data/prices.json")); uni = json.load(open("data/universe.json"))
fj = json.load(open("data/fundamentals.json")) if __import__("os").path.exists("data/fundamentals.json") else {"as_of": None, "data": {}}
elig = {s: v for s, v in prices.items() if len(v) >= MIN_BARS}
print("left out (almost no history):", sorted(set(prices) - set(elig)) or "none")
union = sorted(set().union(*[{b["date"] for b in v} for v in elig.values()]))
for s in list(elig):                                            # drop stocks with many missing days
    ds = {b["date"] for b in elig[s]}; a, z = min(ds), max(ds)
    miss = sum(1 for d in union if a <= d <= z and d not in ds)
    if miss > 10: print(f"left out (missing {miss} days):", s); del elig[s]
firstd = {s: min(x["date"] for x in v) for s, v in elig.items()}
sets = {s: {x["date"] for x in v} for s, v in elig.items()}
dates = [d for d in union if all(d in sets[s] for s in elig if firstd[s] <= d)]   # a day counts if every already-listed stock traded
for need in ("RELIANCE", "TCS", "ITC"):
    if need not in elig: sys.exit(f"{need} is missing - the app needs it. Re-run sync_yf.py.")
if len(dates) < 250: sys.exit(f"Only {len(dates)} sessions. Re-run sync_yf.py.")
import bisect
order = ["RELIANCE"] + sorted(s for s in elig if s != "RELIANCE")
P = {"d": dates, "s": {}}; U = {}
for i, s in enumerate(order):
    m = {b["date"]: b for b in elig[s]}; first = bisect.bisect_left(dates, firstd[s]); fb = m[dates[first]]
    rows = [[fb["o"]] * 4 + [0]] * first + [[m[d]["o"], m[d]["h"], m[d]["l"], m[d]["c"], m[d]["v"]] for d in dates[first:]]   # days before listing: flat placeholder, never shown
    P["s"][s] = rows
    c = [r_[3] for r_ in rows][-251:]; r = [math.log(c[k] / c[k - 1]) for k in range(1, len(c))]
    mu = sum(r) / len(r); vol = round(math.sqrt(sum((x - mu) ** 2 for x in r) / len(r)), 4)
    f = fj["data"].get(s) or {}; ind = uni.get(s, {}).get("industry", "Other")
    h = (i * 137.5) % 360; rgb = colorsys.hls_to_rgb(h / 360, .62, .65)
    U[s] = {"name": uni.get(s, {}).get("name", s), "sector": ind, "cat": ind, "vol": vol, "pe": f.get("pe"), "roe": f.get("roe"),
            "de": None if ind == "Financial Services" else f.get("de"), "first": first, "color": "#%02x%02x%02x" % tuple(int(x * 255) for x in rgb)}
asof = fj.get("as_of"); label = "Yahoo Finance trailing figures" + (f" \u00b7 Snapshot {dt.date.fromisoformat(asof).strftime('%d %b %Y')}" if asof else "")
t = open("SmartInvest.template.html").read()
dump = lambda o: json.dumps(o, separators=(",", ":"), ensure_ascii=True)
t = t.replace("window.SI_PRICES=null;", "window.SI_PRICES=" + dump(P) + ";window.SI_UNIVERSE=" + dump(U) + ";window.SI_META=" + dump({"fundLabel": label}) + ";", 1)
open("SmartInvest.html", "w").write(t)
newer = {s: U[s]["first"] for s in order if U[s]["first"]}
print("newer listings (data starts later):", {s: dates[i] for s, i in newer.items()} or "none")
print(f"built: {len(order)} stocks x {len(dates)} sessions, {dates[0]} -> {dates[-1]}, {len(t)/1e6:.1f} MB")
