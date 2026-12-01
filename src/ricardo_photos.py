"""Cartridge photos from Ricardo (www.ricardo.ch), from a whole category, as tradera_photos.py.

The user, 2026-12-01: the Game Boy games category, https://www.ricardo.ch/de/c/games-82019/gameboy/ (7382 listings
then, 60 a page). Plain curl gets HTTP 403 on Ricardo's pages, so the category and listing pages are read in a
ricardo.ch tab (src/ricardo_tab.js, loaded with the run file this writes); the photos themselves (img.ricardostatic.ch)
load with curl. Each listing page's schema.org Product lists every photo, as
https://img.ricardostatic.ch/images/<uuid>/t_1800x1350/<slug> (a size limit, not a crop: 900x1200 seen). Listings whose
title names another system (ebay_photos.NOT_GAME_BOY) are left out; complete in box (tradera_photos.CIB) come last;
lots are kept (the user, 2026-11-17).
Every photo of a listing is downloaded, one a second (the user, 2026-12-01), with no size limit: make move-downloads'
check (src/check_downloads.py) keeps only photos showing a cartridge with its serial read.

    python3 src/ricardo_photos.py run <pass> > run.js      (the tab's settings, then src/ricardo_tab.js)
    python3 src/ricardo_photos.py ingest <batch.json>      (a batch the tab downloaded)

Photos go to downloaded-photos/ricardo-category/ as ricardo-<id>.jpg, then ricardo-<id>-<n>.jpg, with a listing.json
there, moved to save-new-images-here/ by make move-downloads for make add-photos. Records:
downloaded-photos/ricardo-sources.json (every photo downloaded, also those deleted afterwards: never downloaded again).
"""
import datetime
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import ebay_photos  # noqa: E402
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

OUT = os.environ.get("RICARDO_OUT", ebay_photos.DOWNLOADED)
DROP = os.environ.get("RICARDO_DROP", os.path.join(ebay_photos.DOWNLOADED, "ricardo-category"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "ricardo-sources.json")
CATEGORY = "/de/c/games-82019/gameboy/"
TAB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ricardo_tab.js")


def run_file(pass_name, sources):
    """The tab's settings and script: listings downloaded before are skipped."""
    done = sorted({str(v["item"]) for v in sources.values() if "item" in v})
    settings = {"RC_PASS": pass_name, "RC_CATEGORY": CATEGORY, "RC_OTHER": ebay_photos.NOT_GAME_BOY,
                "RC_CIB": tradera_photos.CIB.pattern, "RC_SKIP": done}
    return "".join(f"window.{k}={json.dumps(v, ensure_ascii=False)};" for k, v in settings.items()) + "\n" + open(TAB).read()


def fetch(item, v, sources, today):
    """Downloads every photo of one listing; records each in sources (not saved). Number of photos kept."""
    kept = 0
    for n, image_url in enumerate(v["images"], 1):
        name = f"ricardo-{item}.jpg" if n == 1 else f"ricardo-{item}-{n}.jpg"
        if name in sources:
            continue
        photo = {} if len(v["images"]) == 1 else {"photo": n, "photos": len(v["images"])}
        os.makedirs(DROP, exist_ok=True)
        path = os.path.join(DROP, name)
        ok = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", "-o", path, image_url],
                            stderr=subprocess.DEVNULL).returncode == 0
        time.sleep(1)
        if not ok:
            if os.path.exists(path):
                os.remove(path)
            print("failed", item, image_url, flush=True)
            continue
        sources[name] = {"item": item, "listing": v["url"], "listing_title": v["title"], "image": image_url,
                         "size": size(path), "cib": tradera_photos.is_cib(v["title"]), "fetched": today, **photo}
        with locked(DROP):
            listing = load(LISTING)
            listing[name] = {"page_url": v["url"], "image_url": image_url, "title_on_page": v["title"],
                             "fetched": today, **photo}
            save(LISTING, listing)
        kept += 1
    return kept


def ingest(batch_file):
    sources = load(SOURCES)
    today = datetime.date.today().isoformat()
    items = json.load(open(batch_file))
    listings = photos = 0
    for item, v in items.items():
        if v.get("images"):
            got = fetch(item, v, sources, today)
            listings += bool(got)
            photos += got
            save(SOURCES, sources)
    print(f"{os.path.basename(batch_file)}: {len(items)} listings, {listings} with photos downloaded, {photos} photos",
          flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "run":  # run <pass>
        sys.stdout.write(run_file(sys.argv[2], load(SOURCES)))
    elif sys.argv[1] == "ingest":  # ingest <batch.json>
        ingest(sys.argv[2])
