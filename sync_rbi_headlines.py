"""Download RBI's RSS feed and export attributable headline metadata."""

import json
from datetime import timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.request import urlopen
from xml.etree import ElementTree


RBI_RSS = "https://rbi.org.in/pressreleases_rss.xml"
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))


def parse_releases(xml: bytes) -> list[dict[str, str]]:
    releases = []
    for item in ElementTree.fromstring(xml).findall("./channel/item"):
        title = item.findtext("title", "").strip()
        link = item.findtext("link", "").strip()
        address = urlsplit(link)
        if not title or address.scheme != "https" or address.hostname not in {"rbi.org.in", "www.rbi.org.in"}:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate", ""))
        except ValueError:
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=INDIA_TIME)
        releases.append({"title": title, "url": link, "publishedAt": published.isoformat()})
    if not releases:
        raise ValueError("RBI returned no valid press releases.")
    return releases


if __name__ == "__main__":
    with urlopen(RBI_RSS, timeout=15) as response:
        print(json.dumps({"items": parse_releases(response.read())}, ensure_ascii=True))
