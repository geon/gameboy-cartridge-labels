"""Cartridge photos from Leboncoin (www.leboncoin.fr, French classifieds), added 2026-12-19 after a trial the user
judged (6 searches of European releases: 10 Game Boy ads, 29 photos, 7 kept with the searched serial, 3 at 10 px/mm
or more; photos mostly 800 px).

The searches run in a www.leboncoin.fr tab (src/leboncoin_tab.js, its run file made by src/search_run.py; curl gets a
block page): the release's title (tradera_photos' query) and "game boy", the first result page, a second search with
the title before its colon or dash when the first finds nothing. The tab gives every ad with its photo links; this
script takes them in, keeps the candidates and downloads their photos with curl (img.leboncoin.fr, rule ad-large),
one a second. An ad is a candidate when its title holds 3/4 of the searched title's words
(tradera_photos.title_matches) and all its numbers, its title or text names the Game Boy, it names no other system
and isn't something other than a cartridge (tradera_photos.NOT_CARTRIDGE, NOT_CARTRIDGE_FR); complete in box last;
lots kept (the user, 2026-11-17). Every photo of up to PER_RELEASE new ads per release, no size limit: make
remove-low-resolution judges px/mm.

    python3 src/leboncoin_photos.py ingest results.json queries.json

Photos go to downloaded-photos/leboncoin-search/ as lbc-<ad id>-<n>.jpg with a listing.json there, checked by
check-downloads and moved by make move-downloads. Records: downloaded-photos/leboncoin-sources.json (every downloaded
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

sys.path.insert(0, os.path.dirname(__file__))
import ebay_photos  # noqa: E402
import kleinanzeigen_photos  # noqa: E402
import search_log  # noqa: E402
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

SITE = "leboncoin"
DROP = os.path.join(ebay_photos.DOWNLOADED, "leboncoin-search")
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(ebay_photos.DOWNLOADED, "leboncoin-sources.json")
PER_RELEASE = tradera_photos.PER_RELEASE
MAX_PHOTOS = 20
PHOTO = re.compile(r"^https://img\.leboncoin\.fr/")
NOT_CARTRIDGE_FR = re.compile(r"\b(notice seule|boite seule|boîte seule|boite vide|boîte vide|sans (la )?cartouche|"
                              r"guide officiel|soluce)\b", re.I)


def short_title(title):
    return " ".join(re.sub(r"[:!?&,/()]", " ", re.split(r":| - ", title)[0]).split())


def queries(releases, run=None, site=SITE):
    """tradera_photos' queries, with the short title for a second search (also Wallapop's)."""
    return [{**q, "short": short_title(q["title"])} for q in tradera_photos.search_queries(releases, site, run)]


def candidate(want, ad):
    have = set(tradera_photos.words(ad["title"]))
    return (tradera_photos.title_matches(want, ad["title"])
            and all(w in have for w in tradera_photos.words(want) if w.isdigit())
            and kleinanzeigen_photos.GAME_BOY.search(ad["title"] + " " + ad.get("body", ""))
            and not tradera_photos.NOT_CARTRIDGE.search(ad["title"]) and not NOT_CARTRIDGE_FR.search(ad["title"])
            and not re.search(ebay_photos.NOT_GAME_BOY + r"|\bpc\b|cd-rom", ad["title"], re.I))


def ingest(results_file, queries_file):
    """results: {release: {query, ads: [{id, title, body, category, url, imgs}]}}; every photo of up to PER_RELEASE new
    candidate ads is downloaded. Each search is recorded in the search log, once per run."""
    sources = load(SOURCES)
    query_of = {q["release"]: q for q in json.load(open(queries_file))}
    have = {v["item"] for v in sources.values()}
    today = datetime.date.today().isoformat()
    for release, found in json.load(open(results_file)).items():
        if release not in query_of:
            continue
        q = query_of[release]
        if search_log.searched(release, SITE, q["run"]):
            continue
        want = q["title"] if found["query"] == q["query"] else q["short"]
        cands = sorted((a for a in found["ads"] if candidate(want, a)),
                       key=lambda a: tradera_photos.boxed_last(a["title"]))
        searched = {"searched_release": release, "searched_serial": q["serial"], "query": found["query"]}
        kept, files = 0, []
        for ad in cands:
            if kept >= PER_RELEASE:
                break
            if ad["id"] in have:
                continue
            have.add(ad["id"])
            urls = [u for u in ad["imgs"] if PHOTO.match(u)][:MAX_PHOTOS]
            got = []
            os.makedirs(DROP, exist_ok=True)
            for n, url in enumerate(urls, 1):
                name = f"lbc-{ad['id']}-{n}.jpg"
                path = os.path.join(DROP, name)
                ok = subprocess.run(["curl", "-sSf", "-A", "Mozilla/5.0", "-o", path, url],
                                    stderr=subprocess.DEVNULL).returncode == 0
                time.sleep(1)
                if not ok:
                    if os.path.exists(path):
                        os.remove(path)
                    print("failed", ad["id"], url, flush=True)
                    continue
                photo = {"photo": n, "photos": len(urls)}
                sources[name] = {"release": release, "serial": q["serial"], "query": found["query"], "item": ad["id"],
                                 "listing": ad["url"], "listing_title": ad["title"], "category": ad.get("category"),
                                 "image": url, "size": size(path), "cib": tradera_photos.is_cib(ad["title"]),
                                 "fetched": today, **photo}
                with locked(DROP):
                    listing = load(LISTING)
                    listing[name] = {"page_url": ad["url"], "image_url": url, "title_on_page": ad["title"], **searched,
                                     "fetched": today, **photo}
                    save(LISTING, listing)
                got.append(f"{os.path.basename(DROP)}/{name}")
            files += got
            kept += bool(got)
        save(SOURCES, sources)
        search_log.record(release, {"site": SITE, "date": today, "run": q["run"], "region": q.get("region"),
                                    "query": found["query"] + " game boy", "results": len(found["ads"]),
                                    "candidates": len(cands), "listings": kept, "too_small": 0, "files": files})
        print(release, len(found["ads"]), "results,", len(cands), "candidates,", kept, "kept,", len(files), "photos",
              flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "ingest":  # ingest <results> <queries>
        ingest(sys.argv[2], sys.argv[3])
