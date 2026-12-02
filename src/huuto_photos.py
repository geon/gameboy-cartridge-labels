"""Cartridge photos from Huuto (www.huuto.net) title searches, as tradera_photos.py.

The user, 2026-12-02: search by title (Huuto's search), the releases short of good photos (src/search_log.py plans
them; a Finnish site: European releases first, others too). The site's pages give plain curl HTTP 403, but its public
API (https://api.huuto.net/1.1/items?words=...&category=...&status=..., JSON) answers curl. Game Boy games are mostly
in two categories, 452 Muut pelit and 457 Nintendo-pelit (2026-12-01: of 2362 items for "game boy", 532 and 362; the
rest PlayStation, Xbox, music, films): a release's title is searched in both, for sale and closed (closed items' photos
still load), one API call a second. An API list gives an item's first photo only; the item itself
(https://api.huuto.net/1.1/items/<id>) every photo. A photo's links are thumbnail (-s.jpg) and medium (-m.jpg, 800 px);
"original" is null, but -orig.jpg in the same place is the photo as uploaded (929x900 seen), and that is downloaded.
A listing is a candidate when its title holds 3/4 of the query's words (tradera_photos.title_matches), names no other
system and isn't something other than a cartridge (tradera_photos.wanted_listing); complete in box come last; lots are
kept (the user, 2026-11-17). Every photo of up to PER_RELEASE listings per release, one a second (the user,
2026-12-01), with no size limit: make move-downloads' check (src/check_downloads.py) keeps only photos showing a
cartridge with its serial read.
(2026-12-01 both categories were downloaded whole instead, by mistake: "game boy", "gameboy", "gba", 1,067 items.)

    python3 src/huuto_photos.py search queries.json      (tradera_photos.search_queries(..., "huuto"))

Photos go to downloaded-photos/huuto-category/ as huuto-<id>.jpg, then huuto-<id>-<n>.jpg, with a listing.json there,
moved to save-new-images-here/ by make move-downloads for make add-photos. Records: downloaded-photos/huuto-sources.json
(every photo downloaded, also those deleted afterwards: never downloaded again); every search in
downloaded-photos/search-log.json (src/search_log.py).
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
import search_log  # noqa: E402
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

OUT = os.environ.get("HUUTO_OUT", ebay_photos.DOWNLOADED)
DROP = os.environ.get("HUUTO_DROP", os.path.join(ebay_photos.DOWNLOADED, "huuto-category"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "huuto-sources.json")
API = "https://api.huuto.net/1.1/items"
CATEGORIES = (452, 457)
STATUSES = (None, "closed")
PER_RELEASE = tradera_photos.PER_RELEASE


def api(params):
    url = API + "?" + urllib.parse.urlencode(params)
    out = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", url], capture_output=True, text=True)
    time.sleep(1)
    if out.returncode:
        raise RuntimeError(f"HTTP error: {url}")
    return json.loads(out.stdout)


def api_item(item):
    out = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", f"{API}/{item}"], capture_output=True, text=True)
    time.sleep(1)
    if out.returncode:
        raise RuntimeError(f"HTTP error: {API}/{item}")
    return json.loads(out.stdout)


def search_items(query):
    """{id: item} the query finds in CATEGORIES, for sale and closed (the first 100 of each)."""
    found = {}
    for category in CATEGORIES:
        for status in STATUSES:
            d = api({"words": query, "category": category, "limit": 100, **({"status": status} if status else {})})
            for v in d.get("items") or []:
                found.setdefault(v["id"], v)
    return found


def original(image):
    return re.sub(r"-[a-z]+\.jpg$", "-orig.jpg", image["links"]["medium"])


def fetch(v, sources, today, q):
    """Downloads every photo of one item (from the item itself: a list gives the first only); records each in sources
    (not saved). Its files."""
    try:
        v = {**v, "images": api_item(v["id"]).get("images") or v.get("images")}
    except RuntimeError:
        print("failed", v["id"], "item", flush=True)
    urls = [original(im) for im in v.get("images") or [] if (im.get("links") or {}).get("medium")]
    page_url = v["links"]["alternative"]
    searched = {"searched_release": q["release"], "searched_serial": q["serial"], "query": q["query"]}
    files = []
    for n, image_url in enumerate(urls, 1):
        name = f"huuto-{v['id']}.jpg" if n == 1 else f"huuto-{v['id']}-{n}.jpg"
        if name in sources:
            continue
        photo = {} if len(urls) == 1 else {"photo": n, "photos": len(urls)}
        os.makedirs(DROP, exist_ok=True)
        path = os.path.join(DROP, name)
        ok = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", "-o", path, image_url],
                            stderr=subprocess.DEVNULL).returncode == 0
        time.sleep(1)
        if not ok:
            if os.path.exists(path):
                os.remove(path)
            print("failed", v["id"], image_url, flush=True)
            continue
        sources[name] = {"item": v["id"], "category": v.get("category"), "listing": page_url, "listing_title": v["title"],
                         "image": image_url, "size": size(path), "cib": tradera_photos.is_cib(v["title"]),
                         "release": q["release"], **searched, "fetched": today, **photo}
        with locked(DROP):
            listing = load(LISTING)
            listing[name] = {"page_url": page_url, "image_url": image_url, "title_on_page": v["title"],
                             "category": v.get("category"), **searched, "fetched": today, **photo}
            save(LISTING, listing)
        files.append(f"{os.path.basename(DROP)}/{name}")
    return files


def search(queries_file):
    """One search per query (release); each recorded in the search log, once per run."""
    sources = load(SOURCES)
    have = {v["item"] for v in sources.values() if "item" in v}
    today = datetime.date.today().isoformat()
    for q in json.load(open(queries_file)):
        if search_log.searched(q["release"], "huuto", q["run"]):
            continue
        try:
            found = search_items(q["query"])
        except RuntimeError as e:
            print("failed", q["release"], e, flush=True)
            time.sleep(60)
            continue
        cands = [v for v in found.values() if tradera_photos.wanted_listing(q["title"], v["title"])]
        cands.sort(key=lambda v: tradera_photos.boxed_last(v["title"]))
        kept, files = 0, []
        for v in cands:
            if kept >= PER_RELEASE:
                break
            if v["id"] in have:
                continue
            have.add(v["id"])
            got = fetch(v, sources, today, q)
            files += got
            kept += bool(got)
            save(SOURCES, sources)
        search_log.record(q["release"], {"site": "huuto", "date": today, "run": q["run"], "region": q.get("region"),
                                         "query": q["query"],
                                         "results": len(found), "candidates": len(cands), "listings": kept,
                                         "too_small": 0, "files": files})
        print(q["release"], len(found), "results,", len(cands), "candidates,", kept, "kept,", len(files), "photos",
              flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "search":  # search <queries.json>
        search(sys.argv[2])
