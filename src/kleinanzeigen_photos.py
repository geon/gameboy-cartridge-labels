"""Cartridge photos from Kleinanzeigen (www.kleinanzeigen.de, German classifieds), added 2026-12-18 after a trial the
user judged (4 searches: 5 Game Boy listings, 13 photos, 3 kept with the searched serial, 2 at 10 px/mm or more).

Searches and listings are plain HTML that curl gets (no tab). A search is the release's title (tradera_photos'
query) and "gameboy": www.kleinanzeigen.de/s-<words joined by ->/k0, its first page (25 ads); when it finds nothing,
once more with the title before its colon or dash. Each ad's title and description come in its ld+json. An ad is a
candidate when its title holds 3/4 of the searched title's words (tradera_photos.title_matches) and all its
numbers, its title or description names the Game Boy (the trial: half the hits were the same game for PS2, PC or
DS), names no other system and isn't something other than a cartridge (tradera_photos.NOT_CARTRIDGE, NOT_CARTRIDGE_DE); complete in box
last; lots kept (the user, 2026-11-17). Every photo of up to PER_RELEASE new ads per release: the ad page's gallery
(galleryimage-element; the page also shows other ads), each at rule $_57 (1200x1600, the largest; $_59 is 720x960).
Pages 3 s apart, photos 1 s. No size limit: make remove-low-resolution judges px/mm.

    python3 src/kleinanzeigen_photos.py search queries.json

Photos go to downloaded-photos/kleinanzeigen-search/ as ka-<ad id>-<n>.jpg with a listing.json there, checked by
check-downloads and moved by make move-downloads. Records: downloaded-photos/kleinanzeigen-sources.json (every
downloaded file, also those deleted afterwards: never downloaded again); every search in
downloaded-photos/search-log.json (src/search_log.py).
"""
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import ebay_photos  # noqa: E402
import search_log  # noqa: E402
import tradera_photos  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

SITE = "kleinanzeigen"
BASE = "https://www.kleinanzeigen.de"
DROP = os.path.join(ebay_photos.DOWNLOADED, "kleinanzeigen-search")
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(ebay_photos.DOWNLOADED, "kleinanzeigen-sources.json")
PER_RELEASE = tradera_photos.PER_RELEASE
MAX_PHOTOS = 20
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
GAME_BOY = re.compile(r"game ?boy|\bgba\b|\bgbc\b|\bgb\b|\b(dmg|cgb|agb)-", re.I)  # or a serial
NOT_CARTRIDGE_DE = re.compile(r"\b(nur (die )?(ovp|anleitung|verpackung|hülle|box|karton)|leerkarton|leerverpackung|"
                              r"ohne (modul|spiel|cartridge)|lösungsbuch|spieleberater|berater|konsole)\b", re.I)
PHOTO = re.compile(r"https://img\.kleinanzeigen\.de/api/v1/prod-ads/images/[0-9a-f]{2}/[0-9a-f-]{36}")


def queries(releases, run=None):
    return tradera_photos.search_queries(releases, SITE, run)


def get(path):
    out = subprocess.run(["curl", "-sSf", "-A", UA, "-H", "Accept-Language: de-DE,de", BASE + path],
                         capture_output=True, text=True)
    time.sleep(3)
    if out.returncode:
        raise RuntimeError(f"HTTP error: {path}")
    return out.stdout


def search_ads(words):
    """[{id, href, title, description}] of the first result page for these words and "gameboy"."""
    slug = "-".join(re.sub(r"[^\w]+", " ", words.lower()).split() + ["gameboy"])
    page = get(f"/s-{slug}/k0")
    ads = {}
    for m in re.finditer(r'data-adid="(\d+)" data-href="([^"]+)".*?<script type="application/ld\+json">(.*?)</script>',
                         page, re.S):
        try:
            ld = json.loads(m.group(3))
        except ValueError:
            continue
        ads.setdefault(m.group(1), {"id": m.group(1), "href": html.unescape(m.group(2)),
                                    "title": ld.get("title") or "", "description": ld.get("description") or ""})
    return list(ads.values())


def candidate(want, ad):
    have = set(tradera_photos.words(ad["title"]))  # numbers must all be there: Arcade Classic No. 1 is not No. 4
    return (tradera_photos.title_matches(want, ad["title"])
            and all(w in have for w in tradera_photos.words(want) if w.isdigit()) and GAME_BOY.search(ad["title"] + " " + ad["description"])
            and not tradera_photos.NOT_CARTRIDGE.search(ad["title"]) and not NOT_CARTRIDGE_DE.search(ad["title"])
            and not re.search(ebay_photos.NOT_GAME_BOY + r"|\bpc\b|cd-rom", ad["title"], re.I))


def photos(ad):
    """The ad's own photos: its gallery's, in order."""
    urls = []
    for block in get(ad["href"]).split("galleryimage-element")[1:]:
        m = PHOTO.search(block)
        if m and m.group(0) not in urls:
            urls.append(m.group(0))
    return [u + "?rule=$_57.AUTO" for u in urls[:MAX_PHOTOS]]


def fetch(ad, q, sources, today):
    """Downloads every photo of one ad; records each in sources (not saved). Its files."""
    try:
        urls = photos(ad)
    except RuntimeError as e:
        print("failed", ad["id"], e, flush=True)
        return []
    page_url = BASE + ad["href"]
    searched = {"searched_release": q["release"], "searched_serial": q["serial"], "query": q["query"]}
    files = []
    os.makedirs(DROP, exist_ok=True)
    for n, url in enumerate(urls, 1):
        name = f"ka-{ad['id']}-{n}.jpg"
        path = os.path.join(DROP, name)
        ok = subprocess.run(["curl", "-sSf", "-A", UA, "-o", path, url], stderr=subprocess.DEVNULL).returncode == 0
        time.sleep(1)
        if not ok:
            if os.path.exists(path):
                os.remove(path)
            print("failed", ad["id"], url, flush=True)
            continue
        photo = {"photo": n, "photos": len(urls)}
        sources[name] = {"release": q["release"], "serial": q["serial"], "query": q["query"], "item": ad["id"],
                         "listing": page_url, "listing_title": ad["title"], "image": url, "size": size(path),
                         "cib": tradera_photos.is_cib(ad["title"]), "fetched": today, **photo}
        with locked(DROP):
            listing = load(LISTING)
            listing[name] = {"page_url": page_url, "image_url": url, "title_on_page": ad["title"], **searched,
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
            ads = search_ads(query)
            short = re.split(r":| - ", q["title"])[0].strip()
            if not ads and short != q["title"]:
                want, query = short, " ".join(re.sub(r"[:!?&,/()]", " ", short).split())
                ads = search_ads(query)
        except RuntimeError as e:
            print("failed", q["release"], e, flush=True)
            time.sleep(60)
            continue
        cands = sorted((a for a in ads if candidate(want, a)), key=lambda a: tradera_photos.boxed_last(a["title"]))
        kept, files = 0, []
        for ad in cands:
            if kept >= PER_RELEASE:
                break
            if ad["id"] in have:
                continue
            have.add(ad["id"])
            got = fetch(ad, q, sources, today)
            files += got
            kept += bool(got)
            save(SOURCES, sources)
        search_log.record(q["release"], {"site": SITE, "date": today, "run": q["run"], "region": q.get("region"),
                                         "query": query + " gameboy", "results": len(ads), "candidates": len(cands),
                                         "listings": kept, "too_small": 0, "files": files})
        print(q["release"], len(ads), "results,", len(cands), "candidates,", kept, "kept,", len(files), "photos",
              flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "search":  # search <queries.json>
        search(sys.argv[2])
