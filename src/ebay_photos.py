"""Cartridge photos from eBay title searches, for the releases short of good photos (src/search_log.py plans them).

The searches run inside an eBay tab (driven through the Claude in Chrome extension; src/ebay_country_tab.js); this
script makes the query list and takes in the search results, downloading the listings' photos at eBay's largest size.
src/search_run.py does both for a site's next searches.

    python3 src/ebay_photos.py queries <site: ebay.com or ebay.de> releases.json > queries.json
    python3 src/ebay_photos.py ingest results.json queries.json
    python3 src/ebay_photos.py store <listings.json> <store name>   (every listing of one seller's store)

Photos go to downloaded-photos/ebay-search/ with a listing.json there; make move-downloads moves them to save-new-images-here/
for make add-photos, when the user is ready to add them (the user, 2026-11-12: a running download must not land in an
add-photos run).
downloaded-photos/sources.json: one record per downloaded file (kept, or deleted by hand afterwards: never downloaded again) (release, query, listing, image URL, size, date).
Every search is recorded in downloaded-photos/search-log.json (src/search_log.py).
"""
import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
import serials  # noqa: E402

DOWNLOADED = "downloaded-photos"  # the downloaders' photos (until make move-downloads) and records
OUT = os.environ.get("EBAY_OUT", DOWNLOADED)  # the downloader's own records
DROP = os.environ.get("EBAY_DROP", os.path.join(DOWNLOADED, "ebay-search"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "sources.json")
PER_RELEASE = 5
MIN_SIDE = 1200  # px, longest side (2026-11-11: at 1000 px most labels came out under 10 px/mm)
OTHER_REGIONS = {  # listing titles naming another region than the release's
    "USA": r"\b(japan|japanese|jpn|jp|ntsc-j|pal|eur|europe|european|uk|german|deutsch|french|fran[cç]ais|spanish|italian|import|chinese|korean)\b|AGB-P-\w{3}[^E\W]"}
# Regions for the searches of given releases (queries with a release list): the release's group, from its cartridge
# serial's suffix, else its game id's last letter. Per group: words added to the query (imports are listed on ebay.com,
# named so). No listing is left out for its region (the user: all cartridge photos are welcome; read-serials reads each
# photo's own serial), nor for naming another Game Boy system: only other systems (NOT_GAME_BOY).
REGION_GROUP = {"USA": "USA", "CAN": "USA", "JPN": "JPN",
                **{r: "EUR" for r in ("EUR", "UKV", "NOE", "FRA", "ESP", "ITA", "HOL", "EUU", "EUB", "FAH", "FRG", "DAN", "AUS", "GRA", "SPA")}}
ID_LETTER_GROUP = {"J": "JPN", "E": "USA", "P": "EUR"}
REGIONS = {"USA": {"query": ""}, "JPN": {"query": "Japan"}, "EUR": {"query": "PAL"}}
NOT_GAME_BOY = r"\b(nds|ds|3ds|psp|gamecube|n64|sega|dreamcast|playstation|ps[1-5x]|sony|xbox|wii|disc|dvd|slps|slus|sles)\b"
SYSTEM = {"agb": "GBA", "cgb": "Game Boy Color", "dmg": "Game Boy"}
OTHER_SYSTEMS = {"agb": r"\b(gbc|game ?boy colou?r|nds|ds|3ds|psp|gamecube|sega)\b",  # listing titles naming another system
                 "cgb": r"\b(gba|advance|nds|ds|3ds|psp|n64|sega)\b", "dmg": r"\b(gba|advance|nds|ds|3ds|psp|n64|sega)\b"}


def load(path):
    return json.load(open(path)) if os.path.exists(path) else {}


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


@contextlib.contextmanager
def locked(folder):
    """Holds folder's lock, so a downloader adding to its listing.json and make move-downloads taking from it don't
    overwrite each other's changes."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def query_title(title):
    t = re.sub(r"^(.*), (The|A|An)( - |$)", r"\2 \1\3", title)
    return re.sub(r"\s+", " ", t.replace(" - ", " ")).strip()


def queries(releases, site="ebay.com", run=None):
    """The queries for the given releases (database ids, or search_log.plan's {release, serial}, in that order): the English or romanized
    title, the system, a region word (REGIONS) and, on ebay.com, "cartridge". Releases with no region, or no Latin word
    the title check can use, are left out. run: the run they're searched in (search_log.run_id)."""
    import search_log  # here: it imports this module
    by_id = {r["id"]: r for r in serials.releases()}
    run = run or search_log.run_id(site)
    out = []
    for t in releases:
        i = t["release"] if isinstance(t, dict) else t
        r = by_id.get(i)
        if r is None:
            continue
        serial, group = region_of(r)
        if isinstance(t, dict) and t.get("region"):
            # the planned region, as the plan names it: the log records it so, and the planner reads it back (2026-12-15:
            # serials like DMG-LS-USA-1 or DMG-JV-GPS gave no region by their suffix, so the release's own was searched
            # instead, the planned one never was, and the same release came back in every run)
            serial, group = t.get("serial") or serial, t["region"]
        elif isinstance(t, dict) and t.get("serial") and REGION_GROUP.get(t["serial"].rsplit("-", 1)[-1]):
            serial, group = t["serial"], REGION_GROUP[t["serial"].rsplit("-", 1)[-1]]  # the planned region's serial
        if group is None or not re.search(r"[A-Za-z]", search_title(r)):
            continue
        title = search_title(r)
        words = (query_title(title), SYSTEM[r["system"]], REGIONS.get(group, {"query": ""})["query"],
                 "cartridge" if site == "ebay.com" else "")
        out.append({"release": i, "serial": serial, "title": title, "region": group, "site": site, "run": run,
                    "query": " ".join(w for w in words if w), "exclude": NOT_GAME_BOY, "require_region": "",
                    "exclude_region": ""})
    return out


ROMANIZED = "ebay-romanized-titles.json"  # romanized titles for releases titled in Japanese script, written by hand


def search_title(r):
    """The title to search a release by: its romanized one (ROMANIZED) if written, else the database's, full-width
    letters made plain (NFKC)."""
    romanized = load(ROMANIZED)
    return romanized.get(r["id"]) or unicodedata.normalize("NFKC", r["title"])


def region_of(r):
    """(serial, region group) of a database record: its first cartridge serial with a known region, else its game
    id's last letter (serial: the id)."""
    for s in serials.cartridge_serials(r):
        group = REGION_GROUP.get(s.rsplit("-", 1)[-1])
        if "-" in s and group:
            return s, group
    return r["id"], ID_LETTER_GROUP.get(r["id"][-1])


def size(path):
    o = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", path], capture_output=True, text=True).stdout
    w, h = (int(re.search(rf"{k}: (\d+)", o).group(1)) for k in ("pixelWidth", "pixelHeight"))
    return [w, h]


def ingest(results_file, queries_file):
    """results: {release: [{item, title, image, images?}]}, items already filtered and ranked in the eBay tab; with
    "images" (the tab's EB_ALL_PHOTOS), every photo of the listing is downloaded (ebay-<item>.jpg, then
    ebay-<item>-<n>.jpg; "photo", "photos" in their records), each checked by check-downloads before it's moved.
    PER_RELEASE counts listings. Each search is recorded in the search log (src/search_log.py), once per run."""
    import search_log  # here: it imports this module
    sources = load(SOURCES)
    query_of = {q["release"]: q for q in json.load(open(queries_file))}
    have_items = {v["listing"].rsplit("/", 1)[1] for v in sources.values()}
    today = datetime.date.today().isoformat()
    for release, items in json.load(open(results_file)).items():
        if release not in query_of:  # taken in before the query file was made again
            continue
        res = dict(query_of[release], items=items)
        if "site" not in res:  # query files from before the search log: the site from the batch's name
            res["site"] = "ebay." + os.path.basename(results_file).split("-")[1]
            res["run"] = os.path.basename(queries_file)
        if search_log.searched(release, res["site"], res["run"]):
            continue
        kept, small, files = 0, 0, []
        pattern = res["exclude_region"] if "exclude_region" in res else OTHER_REGIONS[res["serial"].rsplit("-", 1)[1]]
        other_region = re.compile(pattern, re.I) if pattern else None
        this_region = re.compile(res["require_region"], re.I) if res.get("require_region") else None
        for it in res["items"]:
            if (other_region and other_region.search(it["title"])) or (this_region and not this_region.search(it["title"])):
                continue
            if kept >= PER_RELEASE:
                break
            if it["item"] in have_items:
                continue
            images = it.get("images") or [it["image"]]  # every photo of the listing (EB_ALL_PHOTOS), else its first
            got = 0
            for n, image in enumerate(images, 1):
                name = f"ebay-{it['item']}.jpg" if n == 1 else f"ebay-{it['item']}-{n}.jpg"
                os.makedirs(DROP, exist_ok=True)
                path = os.path.join(DROP, name)
                url = f"https://i.ebayimg.com/images/g/{image}/s-l1600.jpg"
                if subprocess.run(["curl", "-sSf", "-o", path, url]).returncode != 0:
                    continue
                time.sleep(1)
                wh = size(path)
                if max(wh) < MIN_SIDE:
                    os.remove(path)
                    small += 1
                    continue
                photo = {} if len(images) == 1 else {"photo": n, "photos": len(images)}
                sources[name] = {"release": res["release"], "serial": res["serial"], "query": res["query"],
                                 "listing": f"https://www.ebay.com/itm/{it['item']}", "listing_title": it["title"],
                                 "image": url, "size": wh, "fetched": today, **photo}
                with locked(DROP):
                    listing = load(LISTING)
                    listing[name] = {"page_url": sources[name]["listing"], "image_url": url, "title_on_page": it["title"],
                                     "searched_release": res["release"], "searched_serial": res["serial"],
                                     "query": res["query"], "fetched": today, **photo}
                    save(LISTING, listing)
                files.append(f"{os.path.basename(DROP)}/{name}")
                got += 1
            have_items.add(it["item"])
            kept += bool(got)
        save(SOURCES, sources)
        search_log.record(release, {"site": res["site"], "date": today, "run": res["run"], "region": res.get("region"),
                                    "query": res["query"],
                                    "results": None, "candidates": len(res["items"]), "listings": kept,
                                    "too_small": small, "files": files})
        print(res["release"], len(res["items"]), "candidates,", kept, "kept,", small, "too small", flush=True)


STORE_DROP = os.path.join(DOWNLOADED, "ebay-store")
# Not a Game Boy cartridge, in a store's listing titles: manuals, other systems' games, cases and covers, books.
# Lots and Japanese cartridges are kept (the user, 2026-11-17).
NOT_CARTRIDGE = re.compile(r"\bmanual\b|famicom|\bcases?\b|dust cover|connector cover|strategy|\bbook\b|encyclopedia|"
                           r"wonder ?swan", re.I)
CIB = re.compile(r"\b(cib|complete|boxed|with box|w/ ?box|in box)\b", re.I)


def store(listings_file, store_name):
    """Every listing of one seller's store: listings [{item, title, image}], as the eBay tab collected them from the
    store's search pages (the seller's own search, 240 a page). Each listing's first photo at eBay's largest size, those
    not a Game Boy cartridge (NOT_CARTRIDGE) left out, complete-in-box ones last. A photo under MIN_SIDE is recorded as
    too small (never downloaded again) and not kept."""
    listings = [v for v in json.load(open(listings_file)) if not NOT_CARTRIDGE.search(v["title"])]
    listings.sort(key=lambda v: bool(CIB.search(v["title"])))
    sources = load(SOURCES)
    have_items = {v["listing"].rsplit("/", 1)[1] for v in sources.values()}
    listing_path = os.path.join(STORE_DROP, "listing.json")
    today = datetime.date.today().isoformat()
    done = kept = small = 0
    for it in listings:
        if it["item"] in have_items or not it.get("image"):
            continue
        name = f"ebay-{it['item']}.jpg"
        os.makedirs(STORE_DROP, exist_ok=True)
        path = os.path.join(STORE_DROP, name)
        url = f"https://i.ebayimg.com/images/g/{it['image']}/s-l1600.jpg"
        ok = subprocess.run(["curl", "-sSf", "-o", path, url]).returncode == 0
        time.sleep(1)
        if not ok:
            if os.path.exists(path):
                os.remove(path)
            print("failed", it["item"], url, flush=True)
            continue
        wh = size(path)
        record = {"store": store_name, "listing": f"https://www.ebay.com/itm/{it['item']}", "listing_title": it["title"],
                  "image": url, "size": wh, "fetched": today}
        if max(wh) < MIN_SIDE:
            os.remove(path)
            sources[name] = {**record, "too_small": True}
            small += 1
        else:
            sources[name] = record
            with locked(STORE_DROP):
                listing = load(listing_path)
                listing[name] = {"page_url": record["listing"], "image_url": url, "title_on_page": it["title"],
                                 "store": store_name, "fetched": today}
                save(listing_path, listing)
            kept += 1
        have_items.add(it["item"])
        save(SOURCES, sources)
        done += 1
        if done % 50 == 0:
            print(done, "done,", kept, "kept,", small, "too small", flush=True)
    print(done, "done,", kept, "kept,", small, "too small", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "queries":  # queries <site> <releases.json>
        json.dump(queries(json.load(open(sys.argv[3])), sys.argv[2]), sys.stdout, ensure_ascii=False)
    elif sys.argv[1] == "ingest":  # ingest <results> <queries>
        # One eBay ingest at a time: the ebay.com and ebay.de loops both rewrite sources.json whole (2026-12-14: they
        # overlapped daily since 2026-12-09, crashing on sources.json.tmp). Its own lock: record() takes DOWNLOADED's.
        with locked(os.path.join(DOWNLOADED, "ebay-ingest")):
            ingest(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "store":  # store <listings.json> <store name>
        store(sys.argv[2], sys.argv[3])
