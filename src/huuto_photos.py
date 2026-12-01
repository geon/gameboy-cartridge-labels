"""Cartridge photos from Huuto (www.huuto.net), from whole categories, as tradera_photos.py.

The user, 2026-12-01: https://www.huuto.net/osasto/pelit/konsoli-ja-tietokonepelit/muut-pelit/452?q=gameboy. The site's
pages give plain curl HTTP 403, but its public API (https://api.huuto.net/1.1/items?words=...&category=...&status=...,
JSON, up to 500 items a page) answers curl; its lists give an item's first photo only, the item itself
(https://api.huuto.net/1.1/items/<id>, one call an item) every photo. Game Boy games are mostly in two categories:
452 Muut pelit and 457 Nintendo-pelit (2026-12-01: of 2362 items for "game boy", 532 and 362; the rest PlayStation, Xbox,
music, films). Each of WORDS is searched in both, for sale and closed (closed items' photos still load). Items whose title
names another system (ebay_photos.NOT_GAME_BOY) are left out; complete in box (tradera_photos.CIB) come last; lots are
kept (the user, 2026-11-17).
A photo's API links are thumbnail (-s.jpg) and medium (-m.jpg, 800 px); "original" is null, but -orig.jpg in the same
place is the photo as uploaded (929x900 seen), and that is downloaded. Every photo of an item, one a second (the user,
2026-12-01), with no size limit: make move-downloads' check (src/check_downloads.py) keeps only photos showing a
cartridge with its serial read.

    python3 src/huuto_photos.py crawl

Photos go to downloaded-photos/huuto-category/ as huuto-<id>.jpg, then huuto-<id>-<n>.jpg, with a listing.json there,
moved to save-new-images-here/ by make move-downloads for make add-photos. Records: downloaded-photos/huuto-sources.json
(every photo downloaded, also those deleted afterwards: never downloaded again).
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
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

OUT = os.environ.get("HUUTO_OUT", ebay_photos.DOWNLOADED)
DROP = os.environ.get("HUUTO_DROP", os.path.join(ebay_photos.DOWNLOADED, "huuto-category"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "huuto-sources.json")
API = "https://api.huuto.net/1.1/items"
CATEGORIES = (452, 457)
WORDS = ("game boy", "gameboy", "gba")
STATUSES = (None, "closed")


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


def items():
    """{id: item} for every search, in API order."""
    found = {}
    for category in CATEGORIES:
        for words in WORDS:
            for status in STATUSES:
                page = 1
                while True:
                    params = {"words": words, "category": category, "limit": 500, "page": page,
                              **({"status": status} if status else {})}
                    d = api(params)
                    for v in d.get("items") or []:
                        found.setdefault(v["id"], v)
                    print(f"{category} {words!r} {status or 'open'} page {page}: {len(d.get('items') or [])} of {d.get('totalCount')}", flush=True)
                    if not (d.get("links") or {}).get("next") or not d.get("items"):
                        break
                    page += 1
    return found


def original(image):
    return re.sub(r"-[a-z]+\.jpg$", "-orig.jpg", image["links"]["medium"])


def fetch(v, sources, today):
    """Downloads every photo of one item (from the item itself: a list gives the first only); records each in sources
    (not saved). Number of photos kept."""
    try:
        v = {**v, "images": api_item(v["id"]).get("images") or v.get("images")}
    except RuntimeError:
        print("failed", v["id"], "item", flush=True)
    urls = [original(im) for im in v.get("images") or [] if (im.get("links") or {}).get("medium")]
    page_url = v["links"]["alternative"]
    kept = 0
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
                         "fetched": today, **photo}
        with locked(DROP):
            listing = load(LISTING)
            listing[name] = {"page_url": page_url, "image_url": image_url, "title_on_page": v["title"],
                             "category": v.get("category"), "fetched": today, **photo}
            save(LISTING, listing)
        kept += 1
    return kept


def crawl():
    found = items()
    todo = [v for v in found.values() if not re.search(ebay_photos.NOT_GAME_BOY, v["title"], re.I)]
    todo.sort(key=lambda v: tradera_photos.is_cib(v["title"]))  # stable: API order otherwise
    print(f"{len(found)} items, {len(todo)} not naming another system", flush=True)
    sources = load(SOURCES)
    today = datetime.date.today().isoformat()
    done = photos = 0
    for v in todo:
        photos += fetch(v, sources, today)
        save(SOURCES, sources)
        done += 1
        if done % 50 == 0 or done == len(todo):
            print(f"{done} of {len(todo)} items, {photos} photos downloaded", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "crawl":
        crawl()
