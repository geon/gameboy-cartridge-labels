"""Where and when each release was searched for photos, and which releases each site searches next.

The user, 2026-12-02: every release that hasn't received enough quality photos is searched again and again until it has
enough, on every site and with every search method; the current wanted.json (generated/publish/wanted.json) sets the
priority; a site prefers releases of its own region, but other regions aren't left out (collectors import); and what
was searched where and when is kept, to pick the searches most likely to give photos. No passes: searches are recorded
by date.

The log, downloaded-photos/search-log.json: {release: [{"site", "date", "run", "region", "query", "results", "candidates",
"listings", "too_small", "files", ...}]}, one entry per search, oldest first. results: listings the search showed (None
if not known); candidates: those its filters kept; listings: those photos were downloaded from; files: the photos
downloaded (downloaded-photos/<folder>/<file>), whose check (src/check_downloads.py, checked.json) tells which showed a
cartridge with its serial read. run: the run the search was made in (<date>-<site>), so a batch taken in twice counts once.
Searches before 2026-12-02 were moved here from the sites' own records (migrate): their "passes" were dropped, their dates
kept; they have no files (listings: the listings downloaded then).

Which releases a site searches next (plan): those wanted.json says are short of good photos (short > 0), per region (an
old Game Boy release id is shared by its regions), that are due on the site, best first by
    short (wanted.json: how far the release's best print is from enough good photos)
    x region weight (1 for the site's own region, OTHER_REGION for others; Google Lens: 1 for all)
    x yield on the site ((searches that gave photos + 1) / (searches + 1): 1 for a site never tried).
Due: not searched on the site (eBay: on any eBay domain, one domain per search, the user 2026-11-25) for WAIT_FOUND days
after a search that found listings, else WAIT_EMPTY days, doubled for each empty search before it in a row.

    python3 src/search_log.py migrate                        (once: the sites' records into the log)
    python3 src/search_log.py plan <site> <n>                (the site's next n releases, best first)
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ebay_photos import DOWNLOADED, load, locked, save  # noqa: E402

LOG = os.path.join(DOWNLOADED, "search-log.json")
CHECKED = os.path.join(DOWNLOADED, "checked.json")
WANTED = "generated/publish/wanted.json"
SITES = {"ebay.com": "USA", "ebay.de": "EUR", "mercari": "USA", "jauce": "JPN", "tradera": "EUR", "blocket": "EUR",
         "ricardo": "EUR", "huuto": "EUR", "lens": None}  # each site's region (None: every region alike)
OTHER_REGION = 0.3
WAIT_FOUND, WAIT_EMPTY = 7, 30  # days


def group(site):
    return "ebay" if site.startswith("ebay.") else site


def run_id(site, today=None):
    return f"{today or datetime.date.today().isoformat()}-{site}"


def record(release, entry, log_file=None):
    """Adds one search to the log (under its folder's lock); False if its run already has this release."""
    log_file = log_file or LOG
    with locked(os.path.dirname(log_file)):
        log = load(log_file)
        done = log.setdefault(release, [])
        if entry.get("run") and any(e.get("run") == entry["run"] and e["site"] == entry["site"] for e in done):
            return False
        done.append(entry)
        save(log_file, log)
    return True


def update(release, site, run, log_file=None, **fields):
    """Changes the fields of the release's search on the site in that run (Google Lens: its files, once downloaded)."""
    log_file = log_file or LOG
    with locked(os.path.dirname(log_file)):
        log = load(log_file)
        for e in log.get(release, []):
            if e["site"] == site and e.get("run") == run:
                e.update(fields)
        save(log_file, log)


def searched(release, site, run, log=None):
    """Whether the release was searched on the site in this run already."""
    log = load(LOG) if log is None else log
    return any(e["site"] == site and e.get("run") == run for e in log.get(release, []))


def gave_photos(entry, checked):
    """Whether a search gave photos: one of its files kept by the check (or not checked yet), else, for searches from
    before the log, any listing downloaded."""
    if "files" in entry:
        return any(checked.get(f, {"kept": True})["kept"] for f in entry["files"])
    return bool(entry.get("listings"))


def wanted_targets(wanted):
    """{(release, region): {"short", "serial"}} for the releases wanted.json says are short of good photos, per region
    (old Game Boy releases share one id across regions: DMG-SQ is wanted in Europe, not in the USA): the most short of
    their rows, and the serial of that region."""
    out = {}
    for e in wanted:
        if e.get("release") and (e.get("short") or 0) > 0:
            o = out.setdefault((e["release"], e.get("region")), {"short": 0, "serial": (e.get("serials") or [None])[0]})
            o["short"] = max(o["short"], e["short"])
    return out


def days(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def due(entries, today):
    """Whether a release is due on a site, given its searches there (oldest first)."""
    if not entries:
        return True
    last = entries[-1]
    if (last.get("candidates") or 0) > 0:
        return days(last["date"], today) >= WAIT_FOUND
    empty = 0
    for e in reversed(entries):
        if (e.get("candidates") or 0) > 0:
            break
        empty += 1
    return days(last["date"], today) >= WAIT_EMPTY * 2 ** (empty - 1)


def plan(site, wanted=None, log=None, checked=None, today=None):
    """[{"release", "region", "serial", "score"}] the site searches next, best first, one per release."""
    wanted = wanted_targets(json.load(open(WANTED)) if wanted is None else wanted)
    log = load(LOG) if log is None else log
    checked = load(CHECKED) if checked is None else checked
    today = today or datetime.date.today().isoformat()
    home = SITES[site]
    out = []
    for (release, region), w in wanted.items():
        here = sorted((e for e in log.get(release, []) if group(e["site"]) == group(site)
                       and e.get("region") in (None, region)), key=lambda e: e["date"])  # older searches: any region
        if not due(here, today):
            continue
        mine = [e for e in here if e["site"] == site]
        good = sum(gave_photos(e, checked) for e in mine)
        weight = 1.0 if home is None or region == home else OTHER_REGION
        out.append({"release": release, "region": region, "serial": w["serial"],
                    "score": w["short"] * weight * (good + 1) / (len(mine) + 1)})
    out.sort(key=lambda x: -x["score"])
    seen, best = set(), []
    for x in out:  # a release once a run: its best region
        if x["release"] not in seen:
            seen.add(x["release"])
            best.append(x)
    return best


# The sites' own records before the log (migrate): file, site, and how its entries are kept.
OLD = [("searches.json", "ebay"), ("mercari-searches.json", "mercari"), ("jauce-searches.json", "jauce"),
       ("tradera-searches.json", "tradera"), ("blocket-searches.json", "blocket"), ("google-lens-searches.json", "lens")]


def old_entry(site, rec, pass_name=None):
    if site == "ebay":  # eBay passes named their domain: "wanted1-de"; others were ebay.com
        suffix = (pass_name or "").rsplit("-", 1)[-1] if "-" in (pass_name or "") else "com"
        site = "ebay." + suffix
    if site == "lens":
        return {"site": "lens", "date": rec["searched"][:10], "query": rec.get("text"), "label_photo": rec.get("label_photo"),
                "print": rec.get("print"), "results": rec.get("visual_matches"), "candidates": rec.get("picked"),
                "listings": rec.get("picked"), **({"error": rec["error"]} if rec.get("error") else {})}
    return {"site": site, "date": rec["date"], "query": rec.get("query"), "results": rec.get("results"),
            "candidates": rec.get("candidates"), "listings": rec.get("kept"), "too_small": rec.get("too_small")}


def migrate(downloaded=DOWNLOADED, log_file=None):
    """The sites' own search records into the log (entries already there are kept; run once)."""
    log_file = log_file or os.path.join(downloaded, "search-log.json")
    log = load(log_file)
    seen = {(r, e["site"], e["date"], e.get("query"), e.get("label_photo")) for r, es in log.items() for e in es}
    n = 0
    for name, site in OLD:
        path = os.path.join(downloaded, name)
        for key, v in load(path).items():
            if site == "lens":
                release, recs = v.get("release"), [(dict(v, print=key), None)]
            else:
                release = key
                recs = ([(v, None)] if "date" in v else []) + \
                    [(r, p) for p, r in (v.get("passes") or {}).items()] + \
                    [(r, p) for p, r in v.items() if p not in ("passes",) and isinstance(r, dict) and "date" in r]
            if not release:
                continue
            for rec, p in recs:
                e = old_entry(site, rec, p)
                k = (release, e["site"], e["date"], e.get("query"), e.get("label_photo"))
                if k in seen:
                    continue
                seen.add(k)
                log.setdefault(release, []).append(e)
                n += 1
    for es in log.values():
        es.sort(key=lambda e: e["date"])
    save(log_file, log)
    return n


if __name__ == "__main__":
    if sys.argv[1] == "migrate":
        print(migrate(), "searches moved into", LOG)
    elif sys.argv[1] == "plan":  # plan <site> <n>
        for x in plan(sys.argv[2])[:int(sys.argv[3])]:
            print(x["release"], x["region"], x["serial"], round(x["score"], 3))
