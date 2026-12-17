"""Cartridge photos found by Google Lens reverse image search, from the wanted prints' published Lens images.

The searches run inside a www.google.com tab (driven through the Claude in Chrome extension): the page script posts
each image to Lens's upload form into a hidden frame, fetches the "Visual matches" page for it (with a text
added to the image, e.g. "gameboy cartridge") and reads the matches from its HTML: each one's full-size image address
and size, page address and page title. It saves them in batches to ~/Downloads/lens-batch-<n>.json; this script takes
a batch in and downloads the matches that are the right game:

    python3 src/lens_photos.py images <dir> [n]              (one JPEG per release to search, into <dir>; make search
                                                              plans Lens with the other sites, for src/lens_tab.js)
    python3 src/lens_photos.py ingest <batch.json> [<queries.json>]
    python3 src/lens_photos.py retry                         (the failed Yahoo Auctions images again, through Jauce)

Cartridge only: the title says cartridge, cart, loose, only, カセット or ソフトのみ, and names no box, manual or set
(BOX_WORDS).

Right game: the match's page title holds the release's serial code (L8A, AAKJ), or half the words of one of its titles
(English or Japanese script), one of 5 letters or more among them; and names no other system. At least MIN_SIDE px on the long side; not screenshot
or box-art sites (SKIP_HOSTS); not an image already in photo-sources.json or downloaded before (eBay by image id). eBay
images are fetched at s-l1600, the largest; Yahoo Auctions' through Jauce's image proxy (its address in "via"), as
jauce_photos'. One image every 5 to 8 s.

Photos go to downloaded-photos/google-lens/ with a listing.json (page_url, image_url, title_on_page, searched_print,
...), moved to save-new-images-here/ by make move-downloads for make add-photos. Records, as ebay_photos':
downloaded-photos/google-lens-sources.json (every downloaded file, also those deleted by hand afterwards: never
downloaded again); every search in downloaded-photos/search-log.json (src/search_log.py: site "lens", with the print
, label photo and image searched). The image: wanted.json's lens_image for the release's row (src/wanted.py
add_lens, generated/publish/label-photos/<print>.jpg: its print's lens_key label photo, straightened and cropped to the
label, on a cartridge template), as published (the user, 2026-12-17); before 2026-12-17 the straightened label alone,
up to 1024 px (searches with no "image" in the log). Each search records "image": IMAGE and the image's SHA-1. A
release is searched again (search_log.plan, counting only searches with IMAGE) with an image not searched before,
unless its label photo was searched label-only and found listings.
"""
import datetime
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
import serials  # noqa: E402
import ebay_photos  # noqa: E402
import jauce_photos  # noqa: E402
import search_log  # noqa: E402
from ebay_photos import load, locked, save  # noqa: E402

OUT = ebay_photos.DOWNLOADED
DROP = os.path.join(OUT, "google-lens")
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "google-lens-sources.json")
WANTED = "generated/publish/wanted.json"
PRINTS = "prints.json"
GENERATED = "generated"
PUBLISH = "generated/publish"
STRAIGHTENED = "generated/straighten"
IMAGE = search_log.CURRENT["lens"]["image"]  # the kind of image searched now (see the module's docstring)
MIN_SIDE = 1000
SKIP_HOSTS = ("ytimg.com", "mobygames.com", "launchbox-app.com", "lutris.net", "igdb.com", "gamefaqs", "fandom.com",
              "wikipedia.org", "imdb.com", "game-boy-database.com")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
STOP = {"the", "of", "a", "an", "and", "in", "to", "no", "de", "game", "boy", "gameboy", "color", "colour", "advance",
        "gb", "gbc", "gba", "series", "edition", "games", "one", "vs"}
OTHER_SYSTEM = re.compile(
    r"(?<![a-z0-9])(sega|genesis|mega ?drive|game ?gear|master system|famicom(?! ?mini)|snes|super nintendo|"
    r"super famicom|n64|nintendo 64|playstation|ps[1-5]|psp|n?ds|3ds|gamecube|wii|switch|xbox|amiga|atari|neo ?geo|"
    r"pc engine|turbografx|wonderswan)(?![a-z0-9])|" + jauce_photos.NOT_GAME_BOY, re.I)
# A cartridge on its own: the page title must say so and must not name a box, manual or set (boxed listings photograph
# all the pieces, the cartridge a small part of the photo; box and manual art matches the label's). Measured on the
# first 5,432 downloads (those kept in photos/): 33 % without these, 69 % with.
CARTRIDGE_WORDS = re.compile(r"(?<![a-z])(cartridges?|carts?|loose|only)(?![a-z])|カセット|ソフトのみ")
BOX_WORDS = re.compile(r"(?<![a-z])(sealed|new|cib|complete|boxed|box|manual|instructions?|bundle|lot)(?![a-z])|箱|説明書|まとめ|セット")
YAHOO = "https://auctions.c.yimg.jp/"
EBAY_ID = re.compile(r"ebayimg\.com/(?:images/g|\d+/s/[^/]+/z)/([^/]+)/")


def straightened(key):
    return os.path.join(STRAIGHTENED, key.replace("@", "_").replace(",", "_") + ".avif")


def sha1(path):
    return hashlib.sha1(open(path, "rb").read()).hexdigest()


def searched_before(entries, label_photo, image_sha1):
    """Whether a release's Lens searches (the log's) already searched this image, or its label photo label-only with
    listings found."""
    for x in entries:
        if x.get("site") != "lens":
            continue
        if x.get("image") == IMAGE and x.get("image_sha1") == image_sha1:
            return True
        if x.get("image") is None and x.get("label_photo") == label_photo and (x.get("candidates") or 0) > 0:
            return True
    return False


def targets(plan):
    """{release: {"print", "label_photo", "region", "image", "lens_image", "image_sha1"}} for the given releases
    (search_log.plan's entries, in that order) that have something to search: the published Lens image of their row in
    wanted.json (the most short with one), not searched before (searched_before). label_photo: the one the image shows
    (wanted.lens_key, on prints.json's poses)."""
    import wanted as wanted_module
    prints = json.load(open(PRINTS))["prints"]
    log = load(search_log.LOG)
    rows = {}
    for e in json.load(open(WANTED)):
        k = (e["release"], e.get("region"))
        if e.get("lens_image") and e.get("print") and (k not in rows or e["short"] > rows[k]["short"]):
            rows[k] = e
    out = {}
    for t in plan:
        release = t["release"]
        e = rows.get((release, t["region"]))
        if e is None or not os.path.exists(os.path.join(PUBLISH, e["lens_image"])):
            continue
        h = sha1(os.path.join(PUBLISH, e["lens_image"]))
        lp = prints.get(e["print"], {}).get("label_photos", {})
        key = wanted_module.lens_key(list(lp), {k: v["pose"] for k, v in lp.items()}, GENERATED)
        if not searched_before(log.get(release, []), key, h):
            out[release] = {"print": e["print"], "region": t["region"], "label_photo": key, "image": IMAGE,
                            "lens_image": e["lens_image"], "image_sha1": h}
    return out


def write_images(out_dir, chosen):
    """Each target's published image (targets' values, in order) into out_dir as <print>.jpg, as it is, with its
    queue.json (print -> label photo), best first."""
    os.makedirs(out_dir, exist_ok=True)
    queue = {}
    for t in chosen:
        shutil.copyfile(os.path.join(PUBLISH, t["lens_image"]), os.path.join(out_dir, t["print"] + ".jpg"))
        queue[t["print"]] = t["label_photo"]
    save(os.path.join(out_dir, "queue.json"), queue)
    print(f"{len(queue)} prints to search, in {out_dir}")


def bundles(out_dir, max_bytes=9_000_000):
    """The out_dir's JPEGs (queue.json's, in order) in bundles for the tab's file input (src/lens_tab.js), each under
    max_bytes (the browser tool uploads under 10 MB a call): lens-bundle-<n>.bin, a 4-byte big-endian header length,
    the header {labels: {print: label photo}, files: [[name, offset, length]]}, then the JPEGs. Their number."""
    queue = json.load(open(os.path.join(out_dir, "queue.json")))
    groups, size = [[]], 0
    for p in queue:
        n = os.path.getsize(os.path.join(out_dir, p + ".jpg"))
        if groups[-1] and size + n > max_bytes - 100_000:
            groups.append([])
            size = 0
        groups[-1].append(p)
        size += n
    for i, g in enumerate(groups, 1):
        data, files = b"", []
        for p in g:
            b = open(os.path.join(out_dir, p + ".jpg"), "rb").read()
            files.append([p + ".jpg", len(data), len(b)])
            data += b
        head = json.dumps({"labels": {p: queue[p] for p in g}, "files": files}).encode()
        with open(os.path.join(out_dir, f"lens-bundle-{i}.bin"), "wb") as f:
            f.write(len(head).to_bytes(4, "big") + head + data)
    return len(groups)


def images(out_dir, n=None):
    """The next n releases for Lens alone (search_log.plan's for "lens"): their JPEGs into out_dir (write_images).
    make search plans Lens with the other sites, a release on one site only."""
    chosen = list(targets(search_log.plan("lens")).values())
    write_images(out_dir, chosen[:n] if n is not None else chosen)


def words(title):
    t = unicodedata.normalize("NFKC", title).lower()
    if any(ord(c) > 0x3000 for c in t):
        return [w for w in jauce_photos.parts(title) if len(w) > 1]
    return [w for w in re.split(r"[^a-z0-9']+", t.replace("'", "")) if w and w not in STOP]


def right_game(match_title, release, wanted_title):
    """Whether a match's page title names the release (see the module's docstring)."""
    t = unicodedata.normalize("NFKC", match_title or "").lower().replace("'", "").replace("\u2019", "")
    if not t or OTHER_SYSTEM.search(t):
        return False
    code = release.split("-")[-1].lower() if release else None
    if code and re.search(rf"(?<![a-z0-9]){re.escape(code)}(?![a-z0-9])", t):
        return True
    titles = {wanted_title}
    r = serials_db().get(release)
    if r:
        titles |= {x["title"] for x in r.get("titles", [])} | {r["title"]}
    for title in titles:
        ws = words(title)
        found = [w for w in ws if w in t]
        if ws and len(found) >= 0.5 * len(ws) and any(len(w) >= 5 or ord(w[0]) > 0x3000 for w in found):
            return True
    return False


def cartridge_only(match_title):
    """Whether a match's page title says it shows a cartridge on its own (CARTRIDGE_WORDS, none of BOX_WORDS)."""
    t = unicodedata.normalize("NFKC", match_title or "").lower()
    return bool(CARTRIDGE_WORDS.search(t)) and not BOX_WORDS.search(t)


_db = None


def serials_db():
    global _db
    if _db is None:
        _db = {r["id"]: r for r in serials.releases()}
    return _db


def ingest(batch_file, queries_file=None):
    """Records the batch's searches and downloads the right-game matches. queries_file: the run's queries.json, for the
    image each print was searched with (a run's without "image": the straightened label alone)."""
    batch = json.load(open(batch_file))
    images = {q["print"]: q for q in (json.load(open(queries_file)) if queries_file else []) if q.get("image")}
    wanted = {e["print"]: e for e in json.load(open(WANTED))}
    known = open("photo-sources.json").read()
    today = datetime.date.today().isoformat()
    todo = []
    entries = []
    with locked(OUT):
        sources = load(SOURCES)
        known += json.dumps(sources)
        known_ebay = set(EBAY_ID.findall(known))
        for s in batch:
            p = s["print"]
            e = wanted.get(p, {})
            picked = []
            for i, m in enumerate(s["matches"]):
                u = m["image_url"]
                if max(m["width"], m["height"]) < MIN_SIDE or any(h in u.split("/")[2] for h in SKIP_HOSTS):
                    continue
                if not right_game(m.get("title"), e.get("release"), e.get("title", "")) or not cartridge_only(m.get("title")):
                    continue
                eid = EBAY_ID.search(u)
                if eid:
                    if eid.group(1) in known_ebay:
                        continue
                    known_ebay.add(eid.group(1))
                    u = re.sub(r"s-l\d+\.(jpg|jpeg|webp|png)", "s-l1600.jpg", u)
                elif json.dumps(u)[1:-1] in known:
                    continue
                known += json.dumps(u)
                picked.append((i, u, m))
            if e.get("release"):
                entries.append((e["release"], {"site": "lens", "date": (s.get("searched") or today)[:10],
                                               "region": e.get("region"),
                                               "run": batch_file and os.path.basename(batch_file), "query": s.get("text"),
                                               "label_photo": s.get("label_photo"), "print": p,
                                               **({"image": images[p]["image"], "image_sha1": images[p]["image_sha1"]}
                                                  if p in images else {}),
                                               "results": len(s["matches"]), "candidates": len(picked),
                                               "listings": len(picked), "files": [],
                                               **({"error": s["error"]} if s.get("error") else {})}))
            todo += [(p, i, u, m, s, e) for i, u, m in picked]
    for release, entry in entries:  # files: the photos downloaded below, added as they come
        search_log.record(release, entry)
    print(f"{len(batch)} searches, {len(todo)} photos to download", flush=True)
    got = {}
    for n, (p, i, u, m, s, e) in enumerate(todo):
        ext = os.path.splitext(u.split("?")[0])[1].lower()
        ext = ext if ext in (".jpg", ".jpeg", ".png", ".webp", ".avif") else ".jpg"
        name = f"lens-{p}-{today}-{i:02d}{ext}"
        record = {"page_url": m.get("page_url"), "image_url": u, "title_on_page": m.get("title"),
                  "size_on_google": [m["width"], m["height"]], "searched_print": p,
                  "searched_serial": (e.get("serials") or [None])[0], "searched_release": e.get("release"),
                  "query_label_photo": s.get("label_photo"), "query_text": s.get("text"), "fetched": today}
        if fetch(name, record, f"{n + 1}/{len(todo)}"):
            got.setdefault(e.get("release"), []).append(f"{os.path.basename(DROP)}/{name}")
        time.sleep(random.uniform(5, 8))
    for release, entry in entries:
        search_log.update(release, "lens", entry["run"], files=got.get(release, []))


def via(u):
    """The address to fetch an image from: Yahoo Auctions' images through Jauce's proxy (Yahoo refuses downloads
    outside a browser), others as they are."""
    if u.startswith(YAHOO):
        return jauce_photos.PROXY + u[len(YAHOO):]
    return u


def fetch(name, record, label, drop=None, sources_file=None):
    """Downloads record's image_url into drop (default DROP) as name, with its listing.json entry; records it in
    sources_file (default SOURCES; ok or failed). Whether it was downloaded. Also used by src/image_search_photos.py."""
    drop, sources_file = drop or DROP, sources_file or SOURCES
    listing_file = os.path.join(drop, "listing.json")
    tmp = os.path.join(drop, name + ".part")
    os.makedirs(drop, exist_ok=True)
    u = via(record["image_url"])
    rc = subprocess.run(["curl", "-sSL", "--max-time", "60", "-A", UA, "-o", tmp, u]).returncode
    kind = subprocess.run(["file", "-b", "--mime-type", tmp], capture_output=True, text=True).stdout.strip() \
        if os.path.exists(tmp) else ""
    if u != record["image_url"]:
        record = {**record, "via": u}
    with locked(OUT):
        sources = load(sources_file)
        if rc == 0 and kind.startswith("image/"):
            data = open(tmp, "rb").read()
            with locked(drop):
                os.replace(tmp, os.path.join(drop, name))
                listing = load(listing_file)
                listing[name] = record
                save(listing_file, listing)
            sources[name] = {**record, "sha1": hashlib.sha1(data).hexdigest(), "bytes": len(data)}
            print(f"{label} ok {name}", flush=True)
            ok = True
        else:
            if os.path.exists(tmp):
                os.remove(tmp)
            sources[name] = {**record, "failed": f"curl {rc}, {kind or 'no file'}"}
            print(f"{label} FAILED {name} curl {rc} {kind}", flush=True)
            ok = False
        save(sources_file, sources)
    return ok


def retry():
    """Downloads again the failed Yahoo Auctions images (now through Jauce's proxy), one a second."""
    failed = {k: v for k, v in load(SOURCES).items() if "failed" in v and v["image_url"].startswith(YAHOO)}
    for n, (name, v) in enumerate(failed.items()):
        record = {k: x for k, x in v.items() if k != "failed"}
        fetch(name, record, f"{n + 1}/{len(failed)}")
        time.sleep(1)


if __name__ == "__main__":
    if sys.argv[1] == "images":
        images(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else None)
    elif sys.argv[1] == "ingest":
        ingest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif sys.argv[1] == "retry":
        retry()
