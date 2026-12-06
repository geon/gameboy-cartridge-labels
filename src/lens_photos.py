"""Cartridge photos found by Google Lens reverse image search, from the wanted prints' straightened label photos.

The searches run inside a www.google.com tab (driven through the Claude in Chrome extension): the page script posts
each label photo to Lens's upload form into a hidden frame, fetches the "Visual matches" page for it (with a text
added to the image, e.g. "gameboy cartridge") and reads the matches from its HTML: each one's full-size image address
and size, page address and page title. It saves them in batches to ~/Downloads/lens-batch-<n>.json; this script takes
a batch in and downloads the matches that are the right game:

    python3 src/lens_photos.py images <dir> [n]              (one JPEG per release to search, into <dir>; make search
                                                              plans Lens with the other sites, for src/lens_tab.js)
    python3 src/lens_photos.py ingest <batch.json>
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
and label photo searched). A release is searched again (search_log.plan) with a label photo not searched before.
"""
import datetime
import hashlib
import json
import os
import random
import re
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
STRAIGHTENED = "generated/straighten"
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


def targets(plan):
    """{release: {"print", "label_photo", "region"}} for the given releases (search_log.plan's entries, in that order)
    that have something to search: the label photo of their wanted print (wanted.json's row with a print, the most
    short) not searched before, with the highest edge-model label confidence, straightened (generated/straighten/)."""
    prints = json.load(open(PRINTS))["prints"]
    log = load(search_log.LOG)
    rows = {}
    for e in json.load(open(WANTED)):
        k = (e["release"], e.get("region"))
        if e.get("print") and (k not in rows or e["short"] > rows[k]["short"]):
            rows[k] = e
    out = {}
    for t in plan:
        release = t["release"]
        e = rows.get((release, t["region"]))
        if e is None:
            continue
        used = {x.get("label_photo") for x in log.get(release, []) if x["site"] == "lens"}
        lp = prints.get(e["print"], {}).get("label_photos", {})
        keys = [k for k in lp if k not in used and os.path.exists(straightened(k))]
        if keys:
            out[release] = {"print": e["print"], "region": t["region"],
                            "label_photo": max(keys, key=lambda k: lp[k]["pose"].get("edge", {}).get("label_confidence") or 0)}
    return out


def write_images(out_dir, chosen):
    """One JPEG per target (targets' values, in order), long side at most 1024 px, into out_dir, with its queue.json
    (print -> label photo), best first."""
    os.makedirs(out_dir, exist_ok=True)
    queue = {}
    for t in chosen:
        out = os.path.join(out_dir, t["print"] + ".jpg")
        if not os.path.exists(out):
            subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "85", "-Z", "1024",
                            straightened(t["label_photo"]), "--out", out], capture_output=True, check=True)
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


def ingest(batch_file):
    """Records the batch's searches and downloads the right-game matches."""
    batch = json.load(open(batch_file))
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


def fetch(name, record, label):
    """Downloads record's image_url into DROP as name, with its listing.json entry; records it in SOURCES (ok or
    failed). Whether it was downloaded."""
    tmp = os.path.join(DROP, name + ".part")
    os.makedirs(DROP, exist_ok=True)
    u = via(record["image_url"])
    rc = subprocess.run(["curl", "-sSL", "--max-time", "60", "-A", UA, "-o", tmp, u]).returncode
    kind = subprocess.run(["file", "-b", "--mime-type", tmp], capture_output=True, text=True).stdout.strip() \
        if os.path.exists(tmp) else ""
    if u != record["image_url"]:
        record = {**record, "via": u}
    with locked(OUT):
        sources = load(SOURCES)
        if rc == 0 and kind.startswith("image/"):
            data = open(tmp, "rb").read()
            with locked(DROP):
                os.replace(tmp, os.path.join(DROP, name))
                listing = load(LISTING)
                listing[name] = record
                save(LISTING, listing)
            sources[name] = {**record, "sha1": hashlib.sha1(data).hexdigest(), "bytes": len(data)}
            print(f"{label} ok {name}", flush=True)
            ok = True
        else:
            if os.path.exists(tmp):
                os.remove(tmp)
            sources[name] = {**record, "failed": f"curl {rc}, {kind or 'no file'}"}
            print(f"{label} FAILED {name} curl {rc} {kind}", flush=True)
            ok = False
        save(SOURCES, sources)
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
        ingest(sys.argv[2])
    elif sys.argv[1] == "retry":
        retry()
