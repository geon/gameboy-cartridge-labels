"""Cartridge photos from Yahoo! Auctions Japan, searched through Jauce (www.jauce.com, a proxy shop for it).

As ebay_photos.py: the searches run inside a jauce.com tab (driven through the Claude in Chrome extension; a search is
a form post to /directory_list.php, its results in the HTML); this script makes the query list and takes in the
results, downloading each listing's first photo. Yahoo refuses downloads outside a browser (HTTP 403, its image and
thumbnail servers alike), so photos come through Jauce's image proxy (/read_yafile/...), one a second.

    python3 src/jauce_photos.py queries releases.json > queries.json   
    python3 src/jauce_photos.py ingest results.json queries.json

A release is searched by its Japanese title, or short (the title's first word and its numbers, GBA/GBC/GB) when its
last Jauce search was by the full title and found nothing.

Photos go to downloaded-photos/jauce-search/ with a listing.json there (page_url: the Yahoo listing), moved to
save-new-images-here/ by make move-downloads for make add-photos. Records, as ebay_photos':
downloaded-photos/jauce-sources.json (every downloaded file, also those deleted by hand afterwards: never downloaded
again). Every search is recorded in downloaded-photos/search-log.json (src/search_log.py).
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
import serials  # noqa: E402
import ebay_photos  # noqa: E402
import search_log  # noqa: E402
from ebay_photos import load, locked, save, size  # noqa: E402

OUT = os.environ.get("JAUCE_OUT", ebay_photos.DOWNLOADED)
DROP = os.environ.get("JAUCE_DROP", os.path.join(ebay_photos.DOWNLOADED, "jauce-search"))
LISTING = os.path.join(DROP, "listing.json")
SOURCES = os.path.join(OUT, "jauce-sources.json")
PER_RELEASE = 5
MIN_SIDE = 1200  # px, longest side (Yahoo's photo names say their size: i-img1200x900-...)
PROXY = "https://www.jauce.com/read_yafile/https://auc-pctr.c.yimg.jp/i/auctions.c.yimg.jp/"
SYSTEM = {"agb": "ゲームボーイアドバンス", "cgb": "ゲームボーイカラー", "dmg": "ゲームボーイ"}
# Listing titles left out: lots and sets, boxes and manuals (but not "box: none"), guides, consoles, other systems
# (ファミコン, but not the GBA's ファミコンミニ series).
NOT_A_CARTRIDGE = (r"まとめ|セット|\d+本|外箱|空箱|箱(?!なし|無)|説明書(?!なし|無)|ソフト(なし|無し)|攻略本|ガイドブック|ケース|ポスター|チラシ|"
                   r"本体|アダプタ|ケーブル|リプロ|互換")
NOT_GAME_BOY = (r"(?<![A-Za-z0-9])(N?DS|DSi|DS ?Lite|3DS|PSP|PS[1-5]|SFC|N64|Wii|Switch)(?![A-Za-z0-9])|プレイステーション|プレステ|スーパーファミコン|ファミコン(?!ミニ)|"
                r"ゲームキューブ|セガ|サターン|メガドライブ|PCエンジン|ネオジオ|ワンダースワン|ニンテンドー64|スイッチ")


def japanese_title(r):
    """A release's title in Japanese script (gb-game-list's titles), else None."""
    for t in r.get("titles", []):
        if any(ord(c) > 0x3000 for c in t["title"]):
            return t["title"]
    return None


def query_title(title):
    """The title made plain (NFKC: full-width letters, digits and spaces), readings in brackets left out."""
    t = unicodedata.normalize("NFKC", title)
    t = re.sub(r"[(（][^)）]*[)）]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def parts(title):
    """The title's parts a listing's title must hold (see the page script): its words, without punctuation."""
    return [p for p in re.split(r"[\s・:：~〜\-－!！?？、。,.『』「」]+", query_title(title).lower()) if p]


SHORT_SYSTEM = {"agb": "GBA", "cgb": "GBC", "dmg": "GB"}


def short_parts(title):
    """The short query's words: the title's first word (split at spaces and "/"; a Latin one with the next words until
    6 letters, a title in Latin letters only at least two words), then the numbers in the rest not already in them (a
    series' volume), each once."""
    words = [w for w in re.split(r"[\s/／]+", query_title(title)) if w]
    latin = all(ord(c) < 0x3000 for c in "".join(words))
    taken = words[:2] if latin else words[:1]
    while len(taken) < len(words) and len(re.sub(r"[^A-Za-z]", "", " ".join(taken))) < 6 and re.search(r"[A-Za-z]", taken[-1]):
        taken.append(words[len(taken)])
    numbers = []
    for w in words[len(taken):]:
        for n in re.findall(r"\d+", w):
            if n not in numbers and not any(n in t for t in taken):
                numbers.append(n)
    return taken + numbers


def queries(releases, short=None, run=None, site="jauce"):
    """The queries for the given releases (search_log.plan's, in that order); a Japanese one by the
    Japanese-script title and the system's Japanese name; short, by the title's first word and the numbers in it and
    the system's short name (GBA, GBC, GB), a release without a Japanese-script title by its romanized one; others by
    their English title and the system's short name. site: the site searched with them (Mercari Japan uses them too:
    src/mercari_jp_photos.py)."""
    db = {r["id"]: r for r in serials.releases()}
    run = run or search_log.run_id(site)
    log = load(search_log.LOG) if short is None else {}
    out = []
    for t in releases:
        i = t["release"] if isinstance(t, dict) else t
        r = db.get(i)
        if r is None:
            continue
        if not i.endswith("J"):  # imported (the user, 2026-12-02: collectors import): by the English title
            serial, region = ebay_photos.region_of(r)
            if isinstance(t, dict) and t.get("serial"):
                serial, region = t["serial"], t.get("region") or region
            title = ebay_photos.search_title(r)
            if not re.search(r"[A-Za-z]", title):
                continue
            out.append({"release": i, "serial": serial, "region": region, "title": title, "parts": parts(title),
                        "query": f"{ebay_photos.query_title(title)} {SHORT_SYSTEM[r['system']]}", "exclude": NOT_GAME_BOY,
                        "bad": NOT_A_CARTRIDGE, "site": site, "run": run})
            continue
        if short is None:  # short when the last search, by the full title, found nothing
            last = [e for e in log.get(i, []) if e["site"] == site][-1:]
            is_short = bool(last) and not last[0].get("candidates") and not re.search(r"\b(GBA|GBC|GB)$", last[0].get("query") or "")
        else:
            is_short = short
        title = japanese_title(r) or (r["title"].split(" - ")[0] if is_short else None)
        if title is None:
            continue
        serial = next((s for s in serials.cartridge_serials(r) if s.endswith("-JPN")), i)
        region = "JPN"
        if isinstance(t, dict) and t.get("region"):
            # the planned region and serial, so the log records the search the plan asked for (2026-12-15: a J release
            # planned for EUR was logged as JPN, EUR stayed due, and it was searched again in every run)
            serial, region = t.get("serial") or serial, t["region"]
        if is_short:
            words = short_parts(title)
            q = {"parts": [w.lower() for w in words], "query": f"{' '.join(words)} {SHORT_SYSTEM[r['system']]}"}
        else:
            q = {"parts": parts(title), "query": f"{query_title(title)} {SYSTEM[r['system']]}"}
        out.append({"release": i, "serial": serial, "region": region, "title": title, **q, "exclude": NOT_GAME_BOY,
                    "bad": NOT_A_CARTRIDGE,
                    "site": site, "run": run})
    return out


def ingest(results_file, queries_file):
    """results: {release: [{id, title, image (the path after auctions.c.yimg.jp/), w, h, images?}]}, filtered in the
    tab; with "images" (JC_ALL_PHOTOS) every photo of the listing is downloaded (yahoo-<id>-<n>.jpg after the first),
    each checked by check-downloads before it's moved. Each search is recorded in the search log, once per run."""
    sources = load(SOURCES)
    query_of = {q["release"]: q for q in json.load(open(queries_file))}
    have = {v["auction"] for v in sources.values()}
    today = datetime.date.today().isoformat()
    for release, items in json.load(open(results_file)).items():
        if release not in query_of:
            continue
        q = query_of[release]
        if search_log.searched(release, "jauce", q["run"]):
            continue
        kept, small, files = 0, 0, []
        for it in items:
            if kept >= PER_RELEASE:
                break
            if it["id"] in have:
                continue
            if not it.get("images") and max(it.get("w") or 0, it.get("h") or 0) < MIN_SIDE:
                small += 1
                continue
            page_url = f"https://page.auctions.yahoo.co.jp/jp/auction/{it['id']}"
            images = it.get("images") or [it["image"]]  # every photo of the listing (JC_ALL_PHOTOS), else its first
            got = 0
            for n, image in enumerate(images, 1):
                name = f"yahoo-{it['id']}.jpg" if n == 1 else f"yahoo-{it['id']}-{n}.jpg"
                os.makedirs(DROP, exist_ok=True)
                path = os.path.join(DROP, name)
                if subprocess.run(["curl", "-sSf", "-o", path, PROXY + image]).returncode != 0:
                    continue
                time.sleep(1)
                wh = size(path)
                if max(wh) < MIN_SIDE:
                    os.remove(path)
                    small += 1
                    continue
                image_url = "https://auctions.c.yimg.jp/" + image
                photo = {} if len(images) == 1 else {"photo": n, "photos": len(images)}
                sources[name] = {"release": release, "serial": q["serial"], "query": q["query"], "auction": it["id"],
                                 "listing": page_url, "via": f"https://www.jauce.com/auction/{it['id']}",
                                 "listing_title": it["title"], "image": image_url, "size": wh, "fetched": today, **photo}
                with locked(DROP):
                    listing = load(LISTING)
                    listing[name] = {"page_url": page_url, "image_url": image_url, "title_on_page": it["title"],
                                     "via": sources[name]["via"], "searched_release": release,
                                     "searched_serial": q["serial"], "query": q["query"], "fetched": today, **photo}
                    save(LISTING, listing)
                files.append(f"{os.path.basename(DROP)}/{name}")
                got += 1
            if not got:
                continue
            have.add(it["id"])
            kept += 1
        save(SOURCES, sources)
        search_log.record(release, {"site": "jauce", "date": today, "run": q["run"], "region": q.get("region"),
                                    "query": q["query"], "results": None,
                                    "candidates": len(items), "listings": kept, "too_small": small, "files": files})
        print(release, len(items), "candidates,", kept, "kept,", small, "too small", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "queries":  # queries <releases.json>
        json.dump(queries(json.load(open(sys.argv[2]))), sys.stdout, ensure_ascii=False)
    elif sys.argv[1] == "ingest":  # ingest <results> <queries>
        ingest(sys.argv[2], sys.argv[3])
