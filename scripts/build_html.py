#!/usr/bin/env python3
"""Bake data/*.json into SmartInvest.template.html -> SmartInvest.html"""
import argparse, json, sys, math, colorsys, os, bisect, datetime as dt
from pathlib import Path
from nse_final import load_snapshot, reconcile_bar_history

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--forecast-input", type=Path, help="Write aligned training inputs and exit")
parser.add_argument("--all-nse", action="store_true", help="Build the Pages site from the expanded price cache")
args = parser.parse_args()
MIN_BARS = 300   # stocks with at least this many sessions are included, even if listed recently
def jl(p, d): return json.load(open(p)) if os.path.exists(p) else d
prices = jl("data/prices.json", {}); uni = jl("data/universe.json", {}); fj = jl("data/fundamentals.json", {"as_of": None, "data": {}})
final = load_snapshot()
if args.all_nse and not final:
    sys.exit("The expanded site requires a confirmed NSE closing file. Run sync_yf.py first.")
if final:
    prices = reconcile_bar_history(prices, final)
adj = jl("data/adjustments.json", {})
original = {}
elig = {s: [dict(b) for b in v] for s, v in prices.items() if len(v) >= MIN_BARS}
print("left out (almost no history):", sorted(set(prices) - set(elig)) or "none")
for v in elig.values():                                          # repair impossible candles (high/low must contain open and close)
    for b in v: b["h"] = max(b["h"], b["o"], b["c"]); b["l"] = min(b["l"], b["o"], b["c"])
for s, items in adj.items():                                     # known corporate-action fixes (see data/adjustments.json)
    if s not in elig: continue
    for it in items:
        v = elig[s]; i = bisect.bisect_left([b["date"] for b in v], it["before"]); f = it["factor"]
        if 0 < i < len(v) and abs(v[i - 1]["c"] / v[i]["o"] * f - 1) < 0.05:
            original[s] = [v[i]["date"], [[b[k] for k in "ohlcv"] for b in v[:i]]]
            for b in v[:i]:
                for k in "ohlc": b[k] = round(b[k] * f, 2)
                b["v"] = int(b["v"] / f)
            print(f"applied adjustment: {s} before {it['before']} x{f}")
        else: print(f"skipped adjustment (prices already look continuous): {s} {it['before']}")
firstd = {s: v[0]["date"] for s, v in elig.items()}
sets = {s: {b["date"]: b for b in v} for s, v in elig.items()}
dates, ghost = [], []
for d in sorted(set().union(*[set(m) for m in sets.values()])):
    listed = [s for s in elig if firstd[s] <= d]; have = [s for s in listed if d in sets[s]]
    if len(have) < 0.7 * len(listed): continue                   # not a real session (most stocks have no bar)
    if sum(1 for s in have if sets[s][d]["v"] == 0) >= 0.8 * len(have): ghost.append(d); continue   # placeholder day, nothing traded
    dates.append(d)
if ghost: print("days dropped (no real trading):", ghost)
fills = {}
for s in list(elig):                                             # stocks missing too many calendar days are left out
    f0 = bisect.bisect_left(dates, firstd[s]); fills[s] = sum(1 for d in dates[f0:] if d not in sets[s])
    if fills[s] > 10: print(f"left out (missing {fills[s]} days):", s); del elig[s]
for need in ("RELIANCE", "TCS", "ITC"):
    if need not in elig: sys.exit(f"{need} is missing - the app needs it. Re-run sync_yf.py.")
if len(dates) < 250: sys.exit(f"Only {len(dates)} sessions. Re-run sync_yf.py.")
filled = {s: n for s, n in fills.items() if n and s in elig}
if filled: print("missing days filled with the previous close (no volume), will be replaced by real data when available:", filled)
order = ["RELIANCE"] + sorted(s for s in elig if s != "RELIANCE")
P = {"d": dates, "s": {}}; U = {}; jumps = []
for i, s in enumerate(order):
    m = sets[s]; first = bisect.bisect_left(dates, firstd[s]); rows = [[m[dates[first]]["o"]] * 4 + [0]] * first; prev = None
    for d in dates[first:]:
        b = m.get(d)
        if b: r = [b["o"], b["h"], b["l"], b["c"], b["v"]]
        else: r = [prev] * 4 + [0]
        if prev and b and abs(b["c"] / prev - 1) > 0.30: jumps.append((s, d, round((b["c"] / prev - 1) * 100)))
        prev = r[3]; rows.append(r)
    P["s"][s] = rows
    c = [r_[3] for r_ in rows][-251:]; r = [math.log(c[k] / c[k - 1]) for k in range(1, len(c))]
    mu = sum(r) / len(r); vol = round(math.sqrt(sum((x - mu) ** 2 for x in r) / len(r)), 4)
    f = fj["data"].get(s) or {}; ind = uni.get(s, {}).get("industry", "Other")
    h = (i * 137.5) % 360; rgb = colorsys.hls_to_rgb(h / 360, .62, .65)
    U[s] = {"name": uni.get(s, {}).get("name", s), "sector": ind, "cat": ind, "vol": vol, "pe": f.get("pe"), "roe": f.get("roe"),
            "de": None if ind == "Financial Services" else f.get("de"), "first": first, "color": "#%02x%02x%02x" % tuple(int(x * 255) for x in rgb)}
if jumps: print("CHECK - one-day moves over 30% (real crash, or an unadjusted split/demerger?):", jumps)
newer = {s: U[s]["first"] for s in order if U[s]["first"]}
print("newer listings (data starts later):", {s: dates[i] for s, i in newer.items()} or "none")
asof = fj.get("as_of"); label = "Yahoo Finance trailing figures" + (f" \u00b7 Snapshot {dt.date.fromisoformat(asof).strftime('%d %b %Y')}" if asof else "")
t = Path("app/SmartInvest.template.html").read_text(encoding="utf-8")
dump = lambda o: json.dumps(o, separators=(",", ":"), ensure_ascii=True).replace("<", "\\u003c")
meta = {"fundLabel": label}
if args.forecast_input:
    args.forecast_input.write_text(dump([P, original]), encoding="ascii")
    sys.exit(0)
if model := jl("data/forecast-model.json", None):
    meta["forecast"] = model
    meta["beforeAdjustment"] = original
if args.all_nse:
    fund_cache = jl(".nse-cache/fundamentals.json", {})
    cache_as_of = fund_cache.get("as_of") if isinstance(fund_cache, dict) else None
    meta["fundamentalsAsOf"] = cache_as_of or asof
if raw_auth := os.environ.get("SMARTINVEST_GOOGLE_AUTH", "").strip():
    try:
        config = json.loads(raw_auth)
        public_fields = ("apiKey", "authDomain", "projectId", "appId")
        firebase = {field: config[field] for field in public_fields}
        if not all(isinstance(value, str) and value.strip() for value in firebase.values()):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        sys.exit("SMARTINVEST_GOOGLE_AUTH must contain the Firebase web app settings.")
    meta["googleAuth"] = firebase
data_script = "window.SI_PRICES=" + dump(P) + ";window.SI_UNIVERSE=" + dump(U) + ";window.SI_META=" + dump(meta) + ";"
output = Path("SmartInvest.html")
if args.all_nse:
    from export_nse_site import export_history

    output = Path("site/index.html")
    catalogue = export_history(output.parent, prices, U, final)
    data_script += "window.SI_CATALOGUE=" + dump(catalogue) + ";"
    order_desk = Path("app/order-ticket.html")
    published_order_desk = output.parent / "previews" / "order-ticket.html"
    published_order_desk.parent.mkdir(parents=True, exist_ok=True)
    published_order_desk.write_bytes(order_desk.read_bytes())
    heatmap = Path("app/heatmap.html").read_text(encoding="utf-8")
    snapshot = json.loads((output.parent / "heatmap.json").read_text(encoding="ascii"))
    (output.parent / "heatmap.html").write_text(
        heatmap.replace('{"date":"","previous":"","stocks":[]}', dump(snapshot), 1), encoding="utf-8"
    )
t = t.replace("/* INSERT_BACKTEST_LAB */", Path("app/backtest.js").read_text(encoding="utf-8-sig"), 1)
t = t.replace("window.SI_PRICES=null;", data_script, 1)
output.write_text(t, encoding="utf-8")
print(f"built: {len(order)} stocks x {len(dates)} sessions, {dates[0]} -> {dates[-1]}, {len(t)/1e6:.1f} MB")
