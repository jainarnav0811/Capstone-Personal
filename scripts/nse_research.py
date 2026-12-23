"""Generate on-demand research files from the same listing snapshot as Pages."""
import csv
import json
import re
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "company-research"
LISTS = {
    "Mainboard": ("mainboard.csv", {"EQ", "BE", "BZ"}, "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"),
    "SME": ("sme.csv", {"SM", "ST", "SZ"}, "https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"),
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n", encoding="utf-8")


def listings(directory):
    result = {}
    for board,(file,allowed,url) in LISTS.items():
        with (directory/file).open(encoding="utf-8-sig") as stream:
            for raw in csv.DictReader(stream):
                row = {k.strip().replace("_"," ").upper():v.strip() for k,v in raw.items() if k and v}
                series = row.get("SERIES",row.get("SECURITY SERIES"))
                sym = row.get("SYMBOL","").upper()
                if series not in allowed or not re.fullmatch(r"[A-Z0-9][A-Z0-9&_.-]*",sym):
                    continue
                isin = row["ISIN NUMBER"]
                name = row.get("NAME OF COMPANY") or row.get("COMPANY NAME") or row.get("NAME OF THE COMPANY")
                if not name or not re.fullmatch(r"IN[A-Z0-9]{9}[0-9]",isin):
                    raise ValueError(f"Invalid listing for {sym}")
                date = row["DATE OF LISTING"]
                fmt = "%d-%b-%Y" if len(date.split("-")[-1])==4 else "%d-%b-%y"
                result[sym] = dict(symbol=sym,name=name,isin=isin,board=board,series=series,
                                   listed=datetime.strptime(date,fmt).date().isoformat(),source=url)
    if len({r["isin"] for r in result.values()})!=len(result):
        raise ValueError("Duplicate security identifiers")
    return result


def changes(rows):
    if not rows:
        return None
    last = rows[-1]
    periods = []
    for n in [1,20,60,252]:
        if len(rows)>n and rows[-1-n][4]>0:
            old = rows[-1-n]
            periods.append(dict(bars=n,start=old[0],change=round(100*(last[4]/old[4]-1),2)))
    return dict(date=last[0],close=last[4],volume=last[5],periods=periods)


def publish(site,cache):
    folder=site/"data/company-research"
    curated=read(folder/"coverage.json")
    catalog=read(cache/"catalogue.json")
    directory=listings(cache)
    if set(directory)!=set(catalog) or len(directory)<1000:
        raise ValueError("NSE listing and price catalogues differ")
    reference=read(RESEARCH/"reference.json")
    archive=read(RESEARCH/"exchange.json")
    sectors=read(DATA/"heatmap-sectors.json")
    heat=read(site/"heatmap.json")
    groups=defaultdict(list)
    records={}
    for sym,stock in directory.items():
        isin=stock["isin"]
        if sym in curated and curated[sym]["isin"]!=isin:
            raise ValueError(f"Review changed ISIN before serving {sym}")
        if stock["name"]!=catalog[sym]["name"]:
            raise ValueError(f"Different issuer in price catalogue for {sym}")
        ref=reference.get(isin,{})
        sector=ref.get("industry") or sectors.get(sym)
        path=site/"history"/(sym+".json")
        market=changes(read(path)) if path.exists() else None
        stock.update(sector=sector,ref=ref,market=market,asOf=heat["date"])
        if sector and not sym.endswith("-RE") and market and market["date"]==heat["date"]:
            for period in market["periods"]:
                if period["bars"]==20:
                    groups[sector,period["start"]].append((sym,period["change"]))
        if sym not in curated:
            stock["filings"]=archive.get(isin,[])[:30]
        records[sym]=stock
    for (_,start),group in groups.items():
        if len(group)<4:
            continue
        for sym,value in group:
            others=[(s,v) for s,v in group if s!=sym]
            records[sym]["comparison"]=dict(start=start,count=len(others),
                median=round(statistics.median(v for s,v in others),2),change=value,
                examples=[s for s,v in sorted(others)[:5]])
    for sym,record in records.items():
        write(folder/"nse"/(sym+".json"),record)
    write(folder/"nse-index.json",{s:r["isin"] for s,r in sorted(records.items())})
    print("NSE research",len(records),"securities,",sum("comparison" in r for r in records.values()),"peer comparisons")


if __name__=="__main__":
    publish(ROOT/"site",ROOT/".nse-cache")
