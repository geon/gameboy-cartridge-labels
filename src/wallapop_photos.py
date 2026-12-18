"""Cartridge photos from Wallapop (es.wallapop.com, Spanish classifieds), added 2026-12-19 after a trial the user
judged (6 searches of European releases: 61 photos of 19 ads, 15 kept with a serial, 7 at 10 px/mm or more).

Searched with curl through Wallapop's search API (api.wallapop.com/api/v3/search?keywords=...; no tab): it needs a
location, LATITUDE/LONGITUDE (Madrid; without one it searched around Sweden and found nothing). A search is the
release's title (tradera_photos' query) and "game boy", the first page (about 40 items, nearest first); a second with
the title before its colon or dash when the first finds nothing. The items carry their photo links, so no ad pages.
Candidates as Leboncoin's (leboncoin_photos.candidate) and not box or manual only (NOT_CARTRIDGE_ES); complete in box
last; lots kept (the user, 2026-11-17). Every photo of up to PER_RELEASE new ads per release, at pictureSize=W1024
(up to 1200 px; larger sizes give 320 px), one a second, no size limit: make remove-low-resolution judges px/mm.

    python3 src/wallapop_photos.py search queries.json

Photos go to downloaded-photos/wallapop-search/ as wp-<item id>-<n>.jpg with a listing.json there, checked by
check-downloads and moved by make move-downloads. Records: downloaded-photos/wallapop-sources.json (every downloaded
file, also those deleted afterwards: never downloaded again); every search in downloaded-photos/search-log.json
(src/search_log.py).
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
import ebay_photos  # noqa: E402
import leboncoin_photos  # noqa: E402
import search_log  # noqa: E402
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

SITE = "wallapop"
API = "https://api.wallapop.com/api/v3/search"
LATITUDE, LONGITUDE = 40.4168, -3.7038  # Madrid
DROP = os.path.join(ebay_photos.DOWNLOADED, "wallapop-search")
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(ebay_photos.DOWNLOADED, "wallapop-sources.json")
PER_RELEASE = tradera_photos.PER_RELEASE
MAX_PHOTOS = 20
NOT_CARTRIDGE_ES = re.compile(r"\b(caja y manual|solo (la )?(caja|manual)|caja vac[ií]a|sin (el )?cartucho|"
                              r"gu[ií]a)\b", re.I)


def queries(releases, run=None):
    return leboncoin_photos.queries(releases, run, SITE)


def search_items(words):
    url = API + "?" + urllib.parse.urlencode({"keywords": words + " game boy", "latitude": LATITUDE,
                                              "longitude": LONGITUDE, "source": "search_box"})
    out = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", "-H", "X-DeviceOS: 0", "-H", "Accept: application/json",
                          url], capture_output=True, text=True)
    time.sleep(3)
    if out.returncode:
        raise RuntimeError(f"HTTP error: {url}")
    return ((json.loads(out.stdout).get("data") or {}).get("section") or {}).get("payload", {}).get("items") or []


def photo_urls(item):
    urls = []
    for im in item.get("images") or []:
        u = ((im.get("urls") or {}).get("big") or "").split("?")[0]
        if u.startswith("https://cdn.wallapop.com/"):
            urls.append(u + "?pictureSize=W1024")
    return urls[:MAX_PHOTOS]


def fetch(item, q, query, sources, today):
    urls = photo_urls(item)
    page_url = f"https://es.wallapop.com/item/{item.get('web_slug') or item['id']}"
    searched = {"searched_release": q["release"], "searched_serial": q["serial"], "query": query}
    files = []
    os.makedirs(DROP, exist_ok=True)
    for n, url in enumerate(urls, 1):
        name = f"wp-{item['id']}-{n}.jpg"
        path = os.path.join(DROP, name)
        ok = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", "-o", path, url],
                            stderr=subprocess.DEVNULL).returncode == 0
        time.sleep(1)
        if not ok:
            if os.path.exists(path):
                os.remove(path)
            print("failed", item["id"], url, flush=True)
            continue
        photo = {"photo": n, "photos": len(urls)}
        sources[name] = {"release": q["release"], "serial": q["serial"], "query": query, "item": item["id"],
                         "listing": page_url, "listing_title": item["title"], "image": url, "size": size(path),
                         "cib": tradera_photos.is_cib(item["title"]), "fetched": today, **photo}
        with locked(DROP):
            listing = load(LISTING)
            listing[name] = {"page_url": page_url, "image_url": url, "title_on_page": item["title"], **searched,
                             "fetched": today, **photo}
            save(LISTING, listing)
        files.append(f"{os.path.basename(DROP)}/{name}")
    return files


def search(queries_file):
    """One search per query (release), a second with the shorter title when the first finds nothing; each recorded in
    the search log, once per run."""
    sources = load(SOURCES)
    have = {v["item"] for v in sources.values()}
    today = datetime.date.today().isoformat()
    for q in json.load(open(queries_file)):
        if search_log.searched(q["release"], SITE, q["run"]):
            continue
        want, query = q["title"], q["query"]
        try:
            items = search_items(query)
            if not items and q["short"] != query:
                want, query = q["short"], q["short"]
                items = search_items(query)
        except (RuntimeError, ValueError) as e:
            print("failed", q["release"], e, flush=True)
            time.sleep(60)
            continue
        cands = sorted((x for x in items if leboncoin_photos.candidate(want, {"title": x.get("title") or "",
                                                                               "body": x.get("description") or ""})
                        and not NOT_CARTRIDGE_ES.search(x.get("title") or "")),
                       key=lambda x: tradera_photos.boxed_last(x["title"]))
        kept, files = 0, []
        for item in cands:
            if kept >= PER_RELEASE:
                break
            if item["id"] in have:
                continue
            have.add(item["id"])
            got = fetch(item, q, query, sources, today)
            files += got
            kept += bool(got)
            save(SOURCES, sources)
        search_log.record(q["release"], {"site": SITE, "date": today, "run": q["run"], "region": q.get("region"),
                                         "query": query + " game boy", "results": len(items), "candidates": len(cands),
                                         "listings": kept, "too_small": 0, "files": files})
        print(q["release"], len(items), "results,", len(cands), "candidates,", kept, "kept,", len(files), "photos",
              flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "search":  # search <queries.json>
        search(sys.argv[2])
