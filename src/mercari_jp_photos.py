"""Cartridge photos from Mercari Japan (jp.mercari.com), added 2026-12-18 after a trial the user judged.

The searches run in a jp.mercari.com tab (src/mercari_jp_tab.js, its run file made by src/search_run.py), with
Jauce's queries (src/jauce_photos.py: the Japanese-script title and the system's Japanese name, short when the last
search found nothing); this script takes in the tab's results and downloads every photo of each listing with curl
(static.mercdn.net/item/detail/orig/photos/<id>_<n>.jpg, n = 1, 2, ... until one is missing), one a second. Its photos
are at most 1080 px: no size limit here, make remove-low-resolution judges px/mm (the trial: 2 of 5 kept photos at
10 px/mm or more).

    python3 src/mercari_jp_photos.py ingest results.json queries.json

Photos go to downloaded-photos/mercari-jp-search/ with a listing.json there, checked by check-downloads and moved by
make move-downloads. Records: downloaded-photos/mercari-jp-sources.json (every downloaded file, also those deleted
afterwards: never downloaded again); every search in downloaded-photos/search-log.json (src/search_log.py).
"""
import datetime
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import ebay_photos  # noqa: E402
import jauce_photos  # noqa: E402
import search_log  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

SITE = "mercari-jp"
DROP = os.path.join(ebay_photos.DOWNLOADED, "mercari-jp-search")
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(ebay_photos.DOWNLOADED, "mercari-jp-sources.json")
PER_RELEASE = 5  # listings
MAX_PHOTOS = 20  # Mercari allows 20 a listing
PHOTO = "https://static.mercdn.net/item/detail/orig/photos/{id}_{n}.jpg"


def queries(releases, run=None):
    return jauce_photos.queries(releases, run=run, site=SITE)


def ingest(results_file, queries_file):
    """results: {release: [{id, title}]}, filtered in the tab; every photo of up to PER_RELEASE new listings is
    downloaded (mercari-<id>-<n>.jpg). Each search is recorded in the search log, once per run."""
    sources = load(SOURCES)
    query_of = {q["release"]: q for q in json.load(open(queries_file))}
    have = {v["item"] for v in sources.values()}
    today = datetime.date.today().isoformat()
    for release, items in json.load(open(results_file)).items():
        if release not in query_of:
            continue
        q = query_of[release]
        if search_log.searched(release, SITE, q["run"]):
            continue
        kept, files = 0, []
        for it in items:
            if kept >= PER_RELEASE:
                break
            if it["id"] in have:
                continue
            page_url = f"https://jp.mercari.com/item/{it['id']}"
            got = []
            os.makedirs(DROP, exist_ok=True)
            for n in range(1, MAX_PHOTOS + 1):
                name = f"mercari-{it['id']}-{n}.jpg"
                path = os.path.join(DROP, name)
                url = PHOTO.format(id=it["id"], n=n)
                done = subprocess.run(["curl", "-sSf", "-o", path, url], stderr=subprocess.DEVNULL).returncode == 0
                time.sleep(1)
                if not done:  # no photo n: the listing has n - 1
                    if os.path.exists(path):
                        os.remove(path)
                    break
                got.append((n, name, url, size(path)))
            for n, name, url, wh in got:
                photo = {"photo": n, "photos": len(got)}
                sources[name] = {"release": release, "serial": q["serial"], "query": q["query"], "item": it["id"],
                                 "listing": page_url, "listing_title": it["title"], "image": url, "size": wh,
                                 "fetched": today, **photo}
                with locked(DROP):
                    listing = load(LISTING)
                    listing[name] = {"page_url": page_url, "image_url": url, "title_on_page": it["title"],
                                     "searched_release": release, "searched_serial": q["serial"], "query": q["query"],
                                     "fetched": today, **photo}
                    save(LISTING, listing)
                files.append(f"{os.path.basename(DROP)}/{name}")
            have.add(it["id"])
            if got:
                kept += 1
        save(SOURCES, sources)
        search_log.record(release, {"site": SITE, "date": today, "run": q["run"], "region": q.get("region"),
                                    "query": q["query"], "results": None, "candidates": len(items), "listings": kept,
                                    "too_small": 0, "files": files})
        print(release, len(items), "candidates,", kept, "kept,", len(files), "photos", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "ingest":  # ingest <results> <queries>
        ingest(sys.argv[2], sys.argv[3])
