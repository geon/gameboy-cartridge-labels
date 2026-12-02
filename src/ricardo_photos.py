"""Cartridge photos from Ricardo (www.ricardo.ch) title searches, as tradera_photos.py.

The user, 2026-12-02: search in the Game Boy games category (https://www.ricardo.ch/de/c/games-82019/), by title, the
releases short of good photos (src/search_log.py plans them; a Swiss site: European releases first, others too). The
search in the category is <category><query>/ (the user's link, .../games-82019/gameboy/, was the search "gameboy").
Plain curl gets HTTP 403 on Ricardo's pages, so searches and listing pages are read in a ricardo.ch tab
(src/ricardo_tab.js, loaded with the run file src/search_run.py writes); the photos themselves (img.ricardostatic.ch)
load with curl. Each listing page's schema.org Product lists every photo, as
https://img.ricardostatic.ch/images/<uuid>/t_1800x1350/<slug> (a size limit, not a crop: 900x1200 seen).
A listing is a candidate when its title holds 3/4 of the query's words (tradera_photos.title_matches), names no other
system and isn't something other than a cartridge (tradera_photos.wanted_listing); complete in box come last; lots are
kept (the user, 2026-11-17). Every photo of up to PER_RELEASE listings per release is downloaded, one a second (the
user, 2026-12-01), with no size limit: make move-downloads' check (src/check_downloads.py) keeps only photos showing a
cartridge with its serial read.
(2026-12-01 the whole category was downloaded instead, by mistake: 3,628 of its 7,347 listings, ricardo-<id>.jpg.)

    python3 src/ricardo_photos.py queries releases.json > queries.json
    python3 src/ricardo_photos.py ingest <batch.json> <queries.json>   (a batch the tab downloaded)

Photos go to downloaded-photos/ricardo-category/ as ricardo-<id>.jpg, then ricardo-<id>-<n>.jpg, with a listing.json
there, moved to save-new-images-here/ by make move-downloads for make add-photos. Records:
downloaded-photos/ricardo-sources.json (every photo downloaded, also those deleted afterwards: never downloaded again);
every search in downloaded-photos/search-log.json (src/search_log.py).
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
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

OUT = os.environ.get("RICARDO_OUT", ebay_photos.DOWNLOADED)
DROP = os.environ.get("RICARDO_DROP", os.path.join(ebay_photos.DOWNLOADED, "ricardo-category"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "ricardo-sources.json")
CATEGORY = "/de/c/games-82019/"
PER_RELEASE = tradera_photos.PER_RELEASE
TAB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ricardo_tab.js")


def queries(releases, run=None):
    return tradera_photos.search_queries(releases, "ricardo", run)


def run_file(queue, run):
    """The tab's settings and script."""
    settings = {"RC_RUN": run, "RC_CATEGORY": CATEGORY, "RC_OTHER": ebay_photos.NOT_GAME_BOY,
                "RC_STOP": sorted(tradera_photos.STOP), "RC_PER_RELEASE": PER_RELEASE, "RC_QUEUE": queue}
    return "".join(f"window.{k}={json.dumps(v, ensure_ascii=False)};" for k, v in settings.items()) + "\n" + open(TAB).read()


def fetch(item, v, sources, today, q):
    """Downloads every photo of one listing; records each in sources (not saved). Its files."""
    files = []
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
        searched = {"searched_release": q["release"], "searched_serial": q["serial"], "query": q["query"]}
        sources[name] = {"item": item, "listing": v["url"], "listing_title": v["title"], "image": image_url,
                         "size": size(path), "cib": tradera_photos.is_cib(v["title"]), "release": q["release"],
                         **searched, "fetched": today, **photo}
        with locked(DROP):
            listing = load(LISTING)
            listing[name] = {"page_url": v["url"], "image_url": image_url, "title_on_page": v["title"], **searched,
                             "fetched": today, **photo}
            save(LISTING, listing)
        files.append(f"{os.path.basename(DROP)}/{name}")
    return files


def ingest(batch_file, queries_file):
    """A batch: {release: {results, candidates: [{id, url, title, images}]}}. Per release, the candidates
    tradera_photos.wanted_listing keeps, complete-in-box last, every photo of up to PER_RELEASE of them; each search
    recorded in the search log, once per run."""
    sources = load(SOURCES)
    query_of = {q["release"]: q for q in json.load(open(queries_file))}
    have = {str(v["item"]) for v in sources.values() if "item" in v}
    today = datetime.date.today().isoformat()
    for release, r in json.load(open(batch_file)).items():
        q = query_of.get(release)
        if q is None or search_log.searched(release, "ricardo", q["run"]):
            continue
        cands = [v for v in r["candidates"] if v.get("images") and tradera_photos.wanted_listing(q["title"], v["title"])]
        cands.sort(key=lambda v: tradera_photos.boxed_last(v["title"]))
        kept, files = 0, []
        for v in cands:
            if kept >= PER_RELEASE:
                break
            if str(v["id"]) in have:
                continue
            have.add(str(v["id"]))
            got = fetch(v["id"], v, sources, today, q)
            files += got
            kept += bool(got)
            save(SOURCES, sources)
        search_log.record(release, {"site": "ricardo", "date": today, "run": q["run"], "region": q.get("region"),
                                    "query": q["query"],
                                    "results": r["results"], "candidates": len(cands), "listings": kept, "too_small": 0,
                                    "files": files})
        print(release, r["results"], "results,", len(cands), "candidates,", kept, "kept,", len(files), "photos", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "queries":  # queries <releases.json>
        json.dump(queries(json.load(open(sys.argv[2]))), sys.stdout, ensure_ascii=False)
    elif sys.argv[1] == "ingest":  # ingest <batch.json> <queries.json>
        ingest(sys.argv[2], sys.argv[3])
