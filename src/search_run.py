"""The sites' next title searches: planned together (src/search_log.py assign: a release on one site only), their
queries written, ready to run. All sites search at once (the user, 2026-12-06).

    python3 src/search_run.py [<site> ...] <n>    (make search N=<n> [SITES="<site> ..."]; default: every site)

n per engine: eBay's domains share one queue of n (one rate limit, one set of listings). Writes, for each site,
downloaded-photos/runs/<run>/ (run: <date>-<site>, -2, -3, ... for more the same day): queries.json, and for the sites
searched in a browser tab (eBay, Mercari, Mercari Japan, Yahoo Flea Market (through Buyee), Leboncoin, Jauce, Tradera, Ricardo, and the image searches of Google, Bing and Yahoo:
src/image_search_photos.py) run.js (the tab's settings, queue and script, to load
in a tab of the site) and ingest-loop.sh (takes in the tab's batches from ~/Downloads as they come, one at a time; log
in ingest.log there). Blocket, Huuto, Kleinanzeigen, Wallapop, OLX and willhaben are searched with curl: their command is printed. Google Lens (src/lens_tab.js,
in a www.google.com tab): also the label photos, queue.json and lens-bundle-<n>.bin for the tab's file input. Before a tab runs on a site
not used before, Chrome must allow the site multiple downloads (a probe of two downloads from the tab).
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ebay_photos  # noqa: E402
import image_search_photos  # noqa: E402
import jauce_photos  # noqa: E402
import lens_photos  # noqa: E402
import kleinanzeigen_photos  # noqa: E402
import leboncoin_photos  # noqa: E402
import mercari_jp_photos  # noqa: E402
import yahoo_flea_photos  # noqa: E402
import mercari_photos  # noqa: E402
import ricardo_photos  # noqa: E402
import search_log  # noqa: E402
import tradera_photos  # noqa: E402
import wallapop_photos  # noqa: E402
import olx_photos  # noqa: E402
import willhaben_photos  # noqa: E402

RUNS = os.path.join(ebay_photos.DOWNLOADED, "runs")
SRC = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SRC)


def tab(script, settings, queue_var, before=()):
    """The run file maker: the settings, the queue, then the scripts (before: shared ones, e.g. google_pace.js)."""
    def run_file(queue, run):
        values = {k: (run if v == "<run>" else v) for k, v in settings.items()}
        return ("".join(f"window.{k}={json.dumps(v, ensure_ascii=False)};" for k, v in values.items()) +
                f"window.{queue_var}={json.dumps(queue, ensure_ascii=False)};\n" +
                "".join(open(os.path.join(SRC, f)).read() + "\n" for f in (*before, script)))
    return run_file


GOOGLE = ("google_pace.js",)  # every www.google.com tab shares Google's pace (the user, 2026-12-17)


def image_search(site):
    return (lambda r, run: image_search_photos.queries(r, site, run),
            tab("image_search_tab.js", {"IS_ENGINE": site.split("-")[0], "IS_RUN": "<run>"}, "IS_QUEUE",
                GOOGLE if site == "google-images" else ()),
            site + "-{run}-batch-*.json", "image_search_photos.py")


# site: (queries(releases, run), run file maker or None, batch file glob, ingest module)
SITES = {
    "ebay.com": (lambda r, run: ebay_photos.queries(r, "ebay.com", run),
                 tab("ebay_country_tab.js", {"EB_SITE": "com", "EB_RUN": "<run>", "EB_SLOT": [0, 2, 75000], "EB_ALL_PHOTOS": 5},
                     "EB_QUEUE"), "ebay-com-batch-{run}-*.json", "ebay_photos.py"),
    "ebay.de": (lambda r, run: ebay_photos.queries(r, "ebay.de", run),
                tab("ebay_country_tab.js", {"EB_SITE": "de", "EB_RUN": "<run>", "EB_SLOT": [1, 2, 75000], "EB_ALL_PHOTOS": 5},
                    "EB_QUEUE"), "ebay-de-batch-{run}-*.json", "ebay_photos.py"),
    "mercari": (lambda r, run: mercari_photos.queries(r, run), tab("mercari_tab.js", {"MC_RUN": "<run>"}, "MC_QUEUE"),
                "mercari-{run}-batch-*.json", "mercari_photos.py"),
    "mercari-jp": (mercari_jp_photos.queries, tab("mercari_jp_tab.js", {"MJ_RUN": "<run>"}, "MJ_QUEUE"),
                   "mercari-jp-{run}-batch-*.json", "mercari_jp_photos.py"),
    "leboncoin": (leboncoin_photos.queries, tab("leboncoin_tab.js", {"LB_RUN": "<run>"}, "LB_QUEUE"),
                  "leboncoin-{run}-batch-*.json", "leboncoin_photos.py"),
    "yahoo-flea": (yahoo_flea_photos.queries, tab("yahoo_flea_tab.js", {"YF_RUN": "<run>"}, "YF_QUEUE"),
                   "yahoo-flea-{run}-batch-*.json", "yahoo_flea_photos.py"),
    "jauce": (lambda r, run: jauce_photos.queries(r, run=run),
              tab("jauce_tab.js", {"JC_RUN": "<run>", "JC_ALL_PHOTOS": 5}, "JC_QUEUE"), "jauce-{run}-batch-*.json",
              "jauce_photos.py"),
    "tradera": (lambda r, run: tradera_photos.search_queries(r, "tradera", run),
                tab("tradera_tab.js", {"TR_RUN": "<run>", "TR_ALL_PHOTOS": 8}, "TR_QUEUE"), "tradera-{run}-batch-*.json",
                "tradera_photos.py"),
    "ricardo": (lambda r, run: ricardo_photos.queries(r, run), ricardo_photos.run_file, "ricardo-{run}-batch-*.json",
                "ricardo_photos.py"),
    "blocket": (lambda r, run: tradera_photos.search_queries(r, "blocket", run), None, None, "blocket_photos.py"),
    "huuto": (lambda r, run: tradera_photos.search_queries(r, "huuto", run), None, None, "huuto_photos.py"),
    "kleinanzeigen": (kleinanzeigen_photos.queries, None, None, "kleinanzeigen_photos.py"),
    "wallapop": (wallapop_photos.queries, None, None, "wallapop_photos.py"),
    "olx": (olx_photos.queries, None, None, "olx_photos.py"),
    "willhaben": (willhaben_photos.queries, None, None, "willhaben_photos.py"),
    "lens": (lambda r, run: [{"release": k, **t, "site": "lens", "run": run} for k, t in lens_photos.targets(r).items()],
             tab("lens_tab.js", {"LQ_RUN": "<run>", "LQ_TEXT": "gameboy cartridge"}, "LQ_QUEUE", GOOGLE),
             "lens-{run}-batch-*.json", "lens_photos.py"),
    **{site: image_search(site) for site in image_search_photos.SITES},
}
TAB_HOST = {"ebay.com": "www.ebay.com", "ebay.de": "www.ebay.de", "mercari": "www.mercari.com", "mercari-jp": "jp.mercari.com",
            "yahoo-flea": "buyee.jp", "leboncoin": "www.leboncoin.fr",
            "jauce": "www.jauce.com",
            "tradera": "www.tradera.com", "ricardo": "www.ricardo.ch", "lens": "www.google.com",
            "google-images": "www.google.com", "bing-images": "www.bing.com", "yahoo-images": "images.search.yahoo.com"}

LOOP = """#!/usr/bin/env bash
# Takes in the {site} tab's batches of run {run} (src/{module} ingest), one at a time, as they come.
cd {root}
R={dir}
mkdir -p "$R/batches"
while true; do
  for f in $(find ~/Downloads -maxdepth 1 -name "{glob}" | sort); do
    mv "$f" "$R/batches/" && .venv/bin/python src/{module} ingest "$R/batches/$(basename "$f")" "$R/queries.json"
  done
  sleep 30
done
"""


def new_run(site, today=None):
    base = search_log.run_id(site, today)
    run, k = base, 1
    while os.path.exists(os.path.join(RUNS, run)):
        k += 1
        run = f"{base}-{k}"
    return run


def prepare(sites, n):
    """The sites' next searches, a release on one site only, n per engine: each run's folder, with what it needs.
    {site: (run, folder, queries)}; a site with nothing to search gets no folder."""
    log = ebay_photos.load(search_log.LOG)
    skip = search_log.queued(log, datetime.date.today().isoformat())
    runs, usable = {}, {}
    for site in sites:  # every due release's query: those without one (no usable title, no label photo) left out
        runs[site] = new_run(site)
        usable[site] = {q["release"]: q for q in SITES[site][0](search_log.plan(site, log=log, skip=skip), runs[site])}
    queues = search_log.assign(sites, n, usable, log=log)
    out = {}
    for site in sites:
        queries = [usable[site][x["release"]] for x in queues[site]]
        if not queries:
            continue
        run, folder = runs[site], os.path.join(RUNS, runs[site])
        os.makedirs(folder)
        ebay_photos.save(os.path.join(folder, "queries.json"), queries)
        run_file, glob, module = SITES[site][1:]
        if site == "lens":  # the label photos, in bundles for the tab; the queue is theirs (LQ_QUEUE unused)
            lens_photos.write_images(folder, queries)
            run_file = tab("lens_tab.js", {"LQ_RUN": "<run>", "LQ_TEXT": "gameboy cartridge",
                                           "LQ_BUNDLES": lens_photos.bundles(folder)}, "LQ_QUEUE", GOOGLE)
        if run_file:
            queue = [q["print"] for q in queries] if site == "lens" else queries
            open(os.path.join(folder, "run.js"), "w").write(run_file(queue, run))
            loop = os.path.join(folder, "ingest-loop.sh")
            open(loop, "w").write(LOOP.format(site=site, run=run, module=module, root=ROOT, dir=folder,
                                              glob=glob.format(run=run)))
            os.chmod(loop, 0o755)
        out[site] = (run, folder, queries)
    return out


def main():
    *sites, n = sys.argv[1:]
    sites = sites or list(SITES)
    for site, (run, out, queries) in prepare(sites, int(n)).items():
        regions = {}
        for q in queries:
            regions[q.get("region")] = regions.get(q.get("region"), 0) + 1
        print(f"{site}: {len(queries)} searches, run {run}, in {out}")
        print("  regions:", ", ".join(f"{k} {v}" for k, v in sorted(regions.items(), key=lambda x: -x[1])))
        if site == "lens":
            print(f"  load {out}/run.js in a www.google.com tab, then its lens-bundle-*.bin in the tab's #lensq input; "
                  f"take its batches in with: nohup {out}/ingest-loop.sh > {out}/ingest.log 2>&1 &")
        elif SITES[site][1]:
            print(f"  load {out}/run.js in a {TAB_HOST[site]} tab; take its batches in with: nohup {out}/ingest-loop.sh > {out}/ingest.log 2>&1 &")
        else:
            print(f"  run: nohup .venv/bin/python src/{SITES[site][3]} search {out}/queries.json > {out}/search.log 2>&1 &")


if __name__ == "__main__":
    main()
