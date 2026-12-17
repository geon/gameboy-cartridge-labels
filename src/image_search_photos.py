"""Cartridge photos from image searches by title: Google Images, Bing and Yahoo (the user, 2026-12-17), for the
releases with no print at all (wanted.json rows without a print).

The query is "gameboy cartridge <title>" (QUERY; the user's form). The searches run in a tab of each engine's site
(src/image_search_tab.js, set up by make search), which saves the results of its first results page in batches to
~/Downloads; this script takes a batch in and downloads the results that are the right game:

    python3 src/image_search_photos.py ingest <batch.json> [<queries.json>]

Right game: the result's page title names the release (src/lens_photos.py right_game: its serial code, or half the
words of one of its titles, and no other system). Left out: no image; screenshot, box-art and database sites
(lens_photos.SKIP_HOSTS and SKIP_HOSTS); titles naming a box, manual or set (lens_photos.BOX_WORDS: in a trial of 7
photo-less games, 2 of 12 such downloads showed a cartridge, 49 of 146 others); images already in photo-sources.json or
downloaded before by any search (eBay by image id). Unlike Lens, the page title needn't say "cartridge": the query says
it, and most shop pages don't repeat it (36 of the trial's 62 cartridge photos would have been lost). No size limit
here: the engines don't all tell it, and make remove-low-resolution judges by pixels per mm at the label. At most
MAX_PER_SEARCH downloads a search, in the engine's order; eBay images fetched at s-l1600, the largest. One image every 5
to 8 s.

Photos go to downloaded-photos/<site>/ (site: google-images, bing-images, yahoo-images) with a listing.json
(page_url, image_url, title_on_page, searched_release, query_text, rank, ...), checked by make check-downloads and moved
by make move-downloads like every download. Records: downloaded-photos/<site>-sources.json (every downloaded file, also
those deleted afterwards: never downloaded again); every search in downloaded-photos/search-log.json
(src/search_log.py, with its files).
"""
import datetime
import json
import os
import random
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lens_photos  # noqa: E402
import search_log  # noqa: E402
from ebay_photos import DOWNLOADED, load, locked  # noqa: E402

SITES = ("google-images", "bing-images", "yahoo-images")
QUERY = "gameboy cartridge {title}"
MAX_PER_SEARCH = 20
SKIP_HOSTS = ("youtube.com", "khinsider.com", "emu-land.net", "romsgames.net", "retrovault.ch", "vgchartz.com",
              "tcrf.net", "gametrack.app", "jestr.gg", "retroshelf.io", "coleka.com", "juegomania.org", "full-set.net",
              "gamegear.net", "wikia.nocookie.net", "romhustler", "emuparadise", "vimm.net", "retrostic", "thegamesdb.net",
              "history-games.com", "romhacking.net", "romsfun.com", "nesninja.com", "lookaside.instagram.com",
              "video-games-museum.com")
EBAY_ID = re.compile(r"i\.ebayimg\.com/images/g/([^/]+)/")
WANTED = search_log.WANTED


def drop(site):
    return os.path.join(DOWNLOADED, site)


def sources_file(site):
    return os.path.join(DOWNLOADED, f"{site}-sources.json")


def photo_less(wanted=None):
    """{(release, region): wanted.json row} of the rows with no print (no photo of the release in that region)."""
    wanted = json.load(open(WANTED)) if wanted is None else wanted
    return {(e["release"], e.get("region")): e for e in wanted if e.get("release") and not e.get("print")}


def queries(plan, site, run, wanted=None):
    """The searches for the given releases (search_log.plan's entries, in order) that have no print: one each."""
    rows = photo_less(wanted)
    out = []
    for t in plan:
        e = rows.get((t["release"], t["region"]))
        if e and e.get("title"):
            out.append({"release": t["release"], "region": t["region"], "serial": (e.get("serials") or [None])[0],
                        "title": e["title"], "query": QUERY.format(title=e["title"]), "site": site, "run": run})
    return out


def host(u):
    return (u or "").split("/")[2] if (u or "").count("/") >= 2 else ""


def usable(r, release, title):
    """Whether a result is worth downloading (see the module's docstring)."""
    if not r.get("image") or not r["image"].startswith("http"):
        return False
    hosts = host(r["image"]) + " " + host(r.get("page"))
    if any(h in hosts for h in lens_photos.SKIP_HOSTS + SKIP_HOSTS):
        return False
    t = (r.get("title") or "").lower()
    return lens_photos.right_game(r.get("title"), release, title) and not lens_photos.BOX_WORDS.search(t)


def known_images():
    """The image addresses (as JSON text) and eBay image ids downloaded before by any source."""
    known = open("photo-sources.json").read() if os.path.exists("photo-sources.json") else ""
    for f in [lens_photos.SOURCES] + [sources_file(s) for s in SITES]:
        known += json.dumps(load(f))
    return known, set(EBAY_ID.findall(known))


def ingest(batch_file, queries_file=None):
    """Records the batch's searches in the search log and downloads the usable results."""
    batch = json.load(open(batch_file))
    by_release = {q["release"]: q for q in (json.load(open(queries_file)) if queries_file else [])}
    today = datetime.date.today().isoformat()
    todo, entries = [], []
    with locked(DOWNLOADED):
        known, known_ebay = known_images()
        for s in batch:
            q = {**by_release.get(s["release"], {}), **s}
            picked = []
            for i, r in enumerate(s.get("results") or []):
                if len(picked) >= MAX_PER_SEARCH:
                    break
                if not usable(r, q["release"], q.get("title", "")):
                    continue
                u = urllib.parse.quote(r["image"], safe=":/?&=%#@+$,;~!*'()[]")  # spaces etc.: curl refuses them raw
                eid = EBAY_ID.search(u)
                if eid:
                    if eid.group(1) in known_ebay:
                        continue
                    known_ebay.add(eid.group(1))
                    u = re.sub(r"s-l\d+\.(jpg|jpeg|webp|png)", "s-l1600.jpg", u)
                elif json.dumps(u)[1:-1] in known:
                    continue
                known += json.dumps(u)
                picked.append((i, u, r))
            entries.append((q["release"], {"site": q["site"], "date": (q.get("searched") or today)[:10],
                                           "region": q.get("region"), "run": q["run"], "query": q.get("query"),
                                           "results": len(s.get("results") or []), "candidates": len(picked),
                                           "listings": len(picked), "files": []}))
            todo += [(q, i, u, r) for i, u, r in picked]
    fresh = [(release, entry) for release, entry in entries if search_log.record(release, entry)]
    todo = [t for t in todo if any(rel == t[0]["release"] for rel, _ in fresh)]  # a batch taken in twice: once
    print(f"{len(batch)} searches, {len(todo)} photos to download", flush=True)
    got = {}
    for n, (q, i, u, r) in enumerate(todo):
        ext = os.path.splitext(u.split("?")[0])[1].lower()
        ext = ext if ext in (".jpg", ".jpeg", ".png", ".webp", ".avif") else ".jpg"
        name = f"{q['site']}-{q['release']}-{today}-{i:02d}{ext}"
        record = {"page_url": r.get("page"), "image_url": u, "title_on_page": r.get("title"),
                  **({"size_on_engine": [r["width"], r["height"]]} if r.get("width") else {}),
                  "searched_release": q["release"], "searched_serial": q.get("serial"), "query_text": q.get("query"),
                  "rank": i, "fetched": today}
        if lens_photos.fetch(name, record, f"{n + 1}/{len(todo)}", drop(q["site"]), sources_file(q["site"])):
            got.setdefault(q["release"], []).append(f"{q['site']}/{name}")
        time.sleep(random.uniform(5, 8))
    for release, entry in fresh:
        search_log.update(release, entry["site"], entry["run"], files=got.get(release, []))


if __name__ == "__main__":
    if sys.argv[1] == "ingest":
        ingest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
