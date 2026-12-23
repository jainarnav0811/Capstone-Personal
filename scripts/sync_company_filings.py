"""Collect public NSE filing notices for the project basket, preserving revisions."""
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1] / "data"
FEEDS = ("Online_announcements", "Financial_Results", "Shareholding_Pattern")
BASE = "https://nsearchives.nseindia.com/content/RSS/"


def canonical(name):
    return re.sub("[^a-z0-9]", "", name.lower().replace("limited", "ltd").replace("&", "and"))


def parse(raw, feed, names):
    rows = ET.fromstring(raw).findall("./channel/item")
    if not rows:
        raise ValueError("Empty NSE feed: " + feed)
    for row in rows:
        symbol = names.get(canonical(row.findtext("title") or ""))
        if not symbol:
            continue
        url = (row.findtext("link") or "").strip()
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in {
            "nsearchives.nseindia.com", "nsearchives.nseindia.in",
            "www.nseindia.com", "www.nseindia.in"
        }:
            continue
        stamp = datetime.strptime(row.findtext("pubDate").strip(), "%d-%b-%Y %H:%M:%S")
        desc = " ".join((row.findtext("description") or "").split())
        if not desc:
            continue
        item = dict(time=stamp.isoformat(), feed=feed, source=url, text=desc[:750])
        if feed == "Shareholding_Pattern":
            match = re.search(r'AS ON DATE\s*:\s*([\dA-Za-z-]+).*?PR_AND_PRGRP:\s*([\d.]+).*?PUBLIC_VAL:\s*([\d.]+)',desc)
            if match:
                period, promoter, public = match.groups()
                datetime.strptime(period,"%d-%b-%Y")
                if 0 <= float(promoter) <= 100 and 0 <= float(public) <= 100 and float(promoter)+float(public)<=100.02:
                    item.update(period=period,promoter=float(promoter),public=float(public))
        yield symbol, item


def main():
    u = json.loads((ROOT / "universe.json").read_text())
    names = {canonical(v["name"]): s for s,v in u.items()}
    dest = ROOT / "company-research"
    if len(names)!=50 or set(u)!=set(json.loads((dest/"coverage.json").read_text())):
        raise ValueError("Review Nifty membership and ISINs before updating")
    updates = {}
    failures = []
    for feed in FEEDS:
        try:
            with urlopen(BASE + feed + ".xml", timeout=35) as response:
                batch = list(parse(response.read(),feed,names))
            for symbol,item in batch:
                updates.setdefault(symbol,[]).append(item)
            print(feed,len(batch))
        except Exception as exc:
            failures.append(f"{feed}: {exc}")
    if failures:
        raise RuntimeError("; ".join(failures))
    for s,items in updates.items():
        path = dest / "reports" / (s+".json")
        doc = json.loads(path.read_text()) if path.exists() else {"symbol":s}
        if doc["symbol"] != s:
            raise ValueError(s)
        history = doc.setdefault("filings",[])
        for item in items:
            if item not in history:
                history.append(item)
        history.sort(key=lambda x:x["time"],reverse=True)
        path.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n")


    coverage = json.loads((dest / "coverage.json").read_text())
    for s, entry in coverage.items():
        entry["report"] = (dest / "reports" / (s + ".json")).is_file()
    (dest / "coverage.json").write_text(json.dumps(coverage, indent=2)+"\n")

if __name__ == "__main__":
    main()
