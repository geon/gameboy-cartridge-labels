"""Cartridge photos from Mercari US (www.mercari.com), searched in a mercari.com tab.

As ebay_photos.py: the searches run inside a www.mercari.com tab (driven through the Claude in Chrome extension). The
results are drawn by the page's own script (from Mercari's API), so the tab script types each query into the site's
search box, presses Enter and reads the listings it shows (item ids and titles), filtered as eBay's: most of the
title's words, no box/lot/manual words (the tab's BAD), not another system (NOT_GAME_BOY). This script makes the query
list (eBay's queries: the English or romanized title, the system, a region word) and takes in the results, downloading
each listing's first photo from u-mercari-images.mercdn.net without parameters: the stored photo (1600 px, or 1080 px
for some uploads; asking for a larger width only scales it up). A photo under MIN_SIDE is not kept.
(Mercari Japan, jp.mercari.com, tried 2026-11-12: its photos are at most 1080 px, and this server refuses them.)

    python3 src/mercari_photos.py queries releases.json > queries.json
    python3 src/mercari_photos.py ingest results.json queries.json

Photos go to downloaded-photos/mercari-search/ with a listing.json there (page_url: the listing), moved to
save-new-images-here/ by make move-downloads for make add-photos. Records: downloaded-photos/mercari-sources.json
(every listing whose photo was downloaded or found too small, also those deleted by hand afterwards: never downloaded
again). Every search is recorded in downloaded-photos/search-log.json (src/search_log.py).
"""
import datetime
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import ebay_photos  # noqa: E402
import search_log  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

OUT = os.environ.get("MERCARI_OUT", ebay_photos.DOWNLOADED)
DROP = os.environ.get("MERCARI_DROP", os.path.join(ebay_photos.DOWNLOADED, "mercari-search"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "mercari-sources.json")
PER_RELEASE = 5
MIN_SIDE = 1200
PHOTO = "https://u-mercari-images.mercdn.net/photos/{id}_{n}.jpg"  # a listing's photos numbered from 1 (403 past the last)
MAX_PHOTOS = 12


def queries(releases, run=None):
    """eBay's queries for the given releases (database ids, in that order; search_log.plan's), without "cartridge"."""
    return [{**q, "query": q["query"].replace(" cartridge", "")}
            for q in ebay_photos.queries(releases, "mercari", run or search_log.run_id("mercari"))]


def ingest(results_file, queries_file):
    """results: {release: [{id, title}]}, filtered in the tab. Every photo of each listing is downloaded (the user,
    2026-12-01): mercari-<id>.jpg, then mercari-<id>-<n>.jpg, until the first number missing; each checked by
    check-downloads before it's moved. PER_RELEASE counts listings."""
    sources = load(SOURCES)
    query_of = {q["release"]: q for q in json.load(open(queries_file))}
    have = {v["item"] for v in sources.values()}
    today = datetime.date.today().isoformat()
    for release, items in json.load(open(results_file)).items():
        q = query_of.get(release)
        if q is None or search_log.searched(release, "mercari", q["run"]):
            continue
        kept, small, files = 0, 0, []
        for it in items:
            if kept >= PER_RELEASE:
                break
            if it["id"] in have:
                continue
            have.add(it["id"])
            page_url = f"https://www.mercari.com/us/item/{it['id']}/"
            got = 0
            for n in range(1, MAX_PHOTOS + 1):  # every photo of the listing: _1, _2, ... until the first missing
                name = f"mercari-{it['id']}.jpg" if n == 1 else f"mercari-{it['id']}-{n}.jpg"
                image_url = PHOTO.format(id=it["id"], n=n)
                os.makedirs(DROP, exist_ok=True)
                path = os.path.join(DROP, name)
                ok = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", "-o", path, image_url],
                                    stderr=subprocess.DEVNULL).returncode == 0
                time.sleep(1)
                if not ok:
                    if os.path.exists(path):
                        os.remove(path)
                    break
                wh = size(path)
                if max(wh) < MIN_SIDE:
                    os.remove(path)
                    small += 1
                    sources[name] = {"release": release, "item": it["id"], "listing": page_url, "size": wh,
                                     "too_small": True, "fetched": today, "photo": n}
                    continue
                sources[name] = {"release": release, "serial": q["serial"], "query": q["query"], "item": it["id"],
                                 "listing": page_url, "listing_title": it["title"], "image": image_url, "size": wh,
                                 "fetched": today, "photo": n}
                with locked(DROP):
                    listing = load(LISTING)
                    listing[name] = {"page_url": page_url, "image_url": image_url, "title_on_page": it["title"],
                                     "searched_release": release, "searched_serial": q["serial"], "query": q["query"],
                                     "fetched": today, "photo": n}
                    save(LISTING, listing)
                files.append(f"{os.path.basename(DROP)}/{name}")
                got += 1
            kept += bool(got)
        save(SOURCES, sources)
        search_log.record(release, {"site": "mercari", "date": today, "run": q["run"], "region": q.get("region"),
                                    "query": q["query"], "results": None,
                                    "candidates": len(items), "listings": kept, "too_small": small, "files": files})
        print(release, len(items), "candidates,", kept, "kept,", small, "too small", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "queries":  # queries <releases.json>
        json.dump(queries(json.load(open(sys.argv[2]))), sys.stdout, ensure_ascii=False)
    elif sys.argv[1] == "ingest":  # ingest <results> <queries>
        ingest(sys.argv[2], sys.argv[3])
