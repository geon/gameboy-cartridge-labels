"""Cartridge photos from willhaben (www.willhaben.at, Austrian classifieds), added 2026-12-19 after a trial the user
judged (6 searches of European releases: 23 photos of 7 ads, 8 kept with a serial, 4 at 10 px/mm or more).

Searched with curl (no tab): the search page www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword=<words>
carries its ads in __NEXT_DATA__ (props.pageProps.searchResult.advertSummaryList.advertSummary), each with its text
(BODY_DYN) and every photo path (ALL_IMAGE_URLS, ";"-separated), so no ad pages. Photos are
cache.willhaben.at/mmo/<path>, the largest size served (mostly 1000-1200 px on the long side). A search is the
release's title (tradera_photos' query) and "game boy"; a second with the title before its colon or dash when the
first finds nothing. Candidates:
leboncoin_photos.candidate (title words, numbers, Game Boy); not box or manual only (tradera_photos.NOT_CARTRIDGE,
kleinanzeigen_photos.NOT_CARTRIDGE_DE, MANUAL_ONLY); complete in box last; lots kept (the user, 2026-11-17). Every photo
of up to PER_RELEASE new ads per release, one a second: make remove-low-resolution judges px/mm.

    python3 src/willhaben_photos.py search queries.json

Photos go to downloaded-photos/willhaben-search/ as willhaben-<ad id>-<n>.jpg with a listing.json there, checked by
check-downloads and moved by make move-downloads. Records: downloaded-photos/willhaben-sources.json (every downloaded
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
import kleinanzeigen_photos  # noqa: E402
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

SITE = "willhaben"
SEARCH = "https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword={}"
IMAGES = "https://cache.willhaben.at/mmo/"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 "
      "Safari/537.36")
DROP = os.path.join(ebay_photos.DOWNLOADED, "willhaben-search")
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(ebay_photos.DOWNLOADED, "willhaben-sources.json")
PER_RELEASE = tradera_photos.PER_RELEASE
MAX_PHOTOS = 20
MANUAL_ONLY = re.compile(r"^(?!.*\b(mit|modul|cartridge|cib|ovp|spiel und)\b).*\b(spielanleitung|anleitung|handbuch)\b",
                         re.I)


def queries(releases, run=None):
    return leboncoin_photos.queries(releases, run, SITE)


def search_items(words):
    url = SEARCH.format(urllib.parse.quote(words + " game boy"))
    out = subprocess.run(["curl", "-sSf", "-A", UA, url], capture_output=True, text=True)
    time.sleep(3)
    if out.returncode:
        raise RuntimeError(f"HTTP error: {url}")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', out.stdout, re.S)
    if not m:
        raise RuntimeError(f"no page data: {url}")
    items = []
    for ad in json.loads(m.group(1))["props"]["pageProps"]["searchResult"]["advertSummaryList"]["advertSummary"] or []:
        at = {x["name"]: x["values"] for x in ad["attributes"]["attribute"]}
        items.append({"id": ad["id"], "title": ad.get("description") or "",
                      "description": " ".join(at.get("BODY_DYN", [])),
                      "url": "https://www.willhaben.at/iad/" + (at.get("SEO_URL") or [""])[0],
                      "photos": [IMAGES + p for p in (at.get("ALL_IMAGE_URLS") or [""])[0].split(";") if p]})
    return items


def photo_urls(item):
    return item["photos"][:MAX_PHOTOS]


def fetch(item, q, query, sources, today):
    urls = photo_urls(item)
    page_url = item["url"]
    searched = {"searched_release": q["release"], "searched_serial": q["serial"], "query": query}
    files = []
    os.makedirs(DROP, exist_ok=True)
    for n, url in enumerate(urls, 1):
        name = f"willhaben-{item['id']}-{n}.jpg"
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
                        and not tradera_photos.NOT_CARTRIDGE.search(x["title"])
                        and not kleinanzeigen_photos.NOT_CARTRIDGE_DE.search(x["title"])
                        and not MANUAL_ONLY.search(x["title"])),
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
