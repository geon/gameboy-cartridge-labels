"""A site's next title searches: planned (src/search_log.py), their queries written, ready to run.

    python3 src/search_run.py <site> <n>       (make search SITE=<site> N=<n>)

Writes downloaded-photos/runs/<run>/ (run: <date>-<site>, -2, -3, ... for more the same day): queries.json, and for the
sites searched in a browser tab (eBay, Mercari, Jauce, Tradera, Ricardo) run.js (the tab's settings, queue and script,
to load in a tab of the site) and ingest-loop.sh (takes in the tab's batches from ~/Downloads as they come, one at a
time; log in ingest.log there). Blocket and Huuto are searched with curl: their command is printed. Before a tab runs on
a site not used before, Chrome must allow the site multiple downloads (a probe of two downloads from the tab).
Google Lens has its own runner: python3 src/lens_photos.py images <dir> <n>.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ebay_photos  # noqa: E402
import jauce_photos  # noqa: E402
import mercari_photos  # noqa: E402
import ricardo_photos  # noqa: E402
import search_log  # noqa: E402
import tradera_photos  # noqa: E402

RUNS = os.path.join(ebay_photos.DOWNLOADED, "runs")
SRC = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SRC)


def tab(script, settings, queue_var):
    def run_file(queue, run):
        values = {k: (run if v == "<run>" else v) for k, v in settings.items()}
        return ("".join(f"window.{k}={json.dumps(v, ensure_ascii=False)};" for k, v in values.items()) +
                f"window.{queue_var}={json.dumps(queue, ensure_ascii=False)};\n" + open(os.path.join(SRC, script)).read())
    return run_file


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
}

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


def prepare(site, n, plan=None):
    """The site's next n searches: the run's folder, with what it needs. (run, folder, queries)."""
    queries_of, run_file, glob, module = SITES[site]
    plan = search_log.plan(site) if plan is None else plan
    run = new_run(site)
    queries = []
    releases = plan
    for i in range(0, len(releases), 200):  # queries leave some releases out (no usable title): fill up to n
        queries += queries_of(releases[i:i + 200], run)
        if len(queries) >= n:
            break
    queries = queries[:n]
    out = os.path.join(RUNS, run)
    os.makedirs(out)
    ebay_photos.save(os.path.join(out, "queries.json"), queries)
    if run_file:
        open(os.path.join(out, "run.js"), "w").write(run_file(queries, run))
        loop = os.path.join(out, "ingest-loop.sh")
        open(loop, "w").write(LOOP.format(site=site, run=run, module=module, root=ROOT, dir=out,
                                          glob=glob.format(run=run)))
        os.chmod(loop, 0o755)
    return run, out, queries


def main():
    site, n = sys.argv[1], int(sys.argv[2])
    run, out, queries = prepare(site, n)
    regions = {}
    for q in queries:
        regions[q["serial"].rsplit("-", 1)[-1]] = regions.get(q["serial"].rsplit("-", 1)[-1], 0) + 1
    print(f"{site}: {len(queries)} searches, run {run}, in {out}")
    print("serial regions:", ", ".join(f"{k} {v}" for k, v in sorted(regions.items(), key=lambda x: -x[1])))
    if SITES[site][1]:
        print(f"load {out}/run.js in a {site} tab; take its batches in with: nohup {out}/ingest-loop.sh > {out}/ingest.log 2>&1 &")
    else:
        print(f"run: nohup .venv/bin/python src/{SITES[site][3]} search {out}/queries.json > {out}/search.log 2>&1 &")


if __name__ == "__main__":
    main()
