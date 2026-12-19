# check-downloads: every downloaded photo checked before it's moved for make add-photos (the user, 2026-12-01: download
# all photos of a listing, keep only those showing a cartridge whose serial is read; first photos too, every download).
# Run by make move-downloads before it moves anything (src/move_downloads.py); on its own: make check-downloads.
# A photo is kept if it shows a cartridge and its serial: on the photo as it is (the user: a good photo needs no
# straightening), the text read (read_text.read, RapidOCR), the label photos found from its serial-looking strings
# (find.find with this one photo: no matches, so no spreading, and no details), each fitted (solve's stage 1 for one
# label photo, fit_label_photo, its first-round choice: the logo placement, else the best supported candidate), and an
# exact serial (one the database knows) lying on a fitted label (solve.strings_on_label). Any game's serial counts.
# A photo kept gets "checked": {"date", "serials"} in its listing.json entry (so in photo-sources.json once added).
# A photo not kept is deleted, with its listing.json entry; the downloaders never fetch it again, since their sources
# files keep every download, deleted or not.
# Every photo checked is recorded in downloaded-photos/checked.json: {"<folder>/<file>": {"date", "sha1", "kept",
# "serials", "why"}}; a photo is checked once (by folder and file name and its SHA-1). Its edges and text are worked
# out in generated/check-downloads/ (cache, by SHA-1).
# With --watch (make check-downloads WATCH=1), it keeps checking new downloads as they come, alongside the downloaders
# (the user, 2026-12-01: the check takes about 5 s a photo with 4 workers, the downloads 1-8 s each), so make
# move-downloads finds them checked.
# One check at a time (a lock, downloaded-photos/.check-lock, held for a whole run): with the watch running, make
# move-downloads doesn't check too, it moves what the watch has checked (two checks deleted photos under each other,
# 2026-12-20). A photo gone before its check (deleted meanwhile) is skipped.
# Usage: check_downloads.py [--workers N] [--watch]
import argparse, contextlib, datetime, fcntl, hashlib, io, json, os, sys, time
from multiprocessing import Pool
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import photos, steps, serials, find, solve, edges, outlines, read_text
from ebay_photos import DOWNLOADED, load, locked, save

RECORD = os.path.join(DOWNLOADED, "checked.json")
WATCH_S = 30
WORK = os.path.join("generated", "check-downloads")
_release_of = None


def sha1_of(path):
    return hashlib.sha1(open(path, "rb").read()).hexdigest()


def init_worker():
    global _release_of
    _release_of = serials.load_database()
    read_text.engine(1)


def check(job):
    """(name, {"sha1", "kept", "serials", "why"}) for one photo: job (name, path, work dir)."""
    name, path, work = job
    try:
        sha1 = sha1_of(path)
    except FileNotFoundError:  # deleted meanwhile
        return name, None
    image = photos.load(path)
    if image is None:
        return name, {"sha1": sha1, "kept": False, "serials": [], "why": "not readable"}
    text_dir, edges_dir = os.path.join(work, "read-text"), os.path.join(work, "edges")
    text_file, edges_file = os.path.join(text_dir, sha1 + ".json"), os.path.join(edges_dir, sha1 + ".npz")
    os.makedirs(text_dir, exist_ok=True)
    os.makedirs(edges_dir, exist_ok=True)
    if not os.path.exists(text_file):
        steps.write_json(text_file, {"size": [image.shape[1], image.shape[0]], "lines": read_text.read(image)})
    text = json.load(open(text_file))
    with contextlib.redirect_stdout(io.StringIO()):  # find's progress lines, meant for a whole run
        found = find.find({sha1: path}, {sha1: text}, [], _release_of, {}, places={})
    lps = [lp for lp in found["label_photos"] if any(t["kind"] == "exact" for t in lp.get("strings") or [])]
    if not lps:
        return name, {"sha1": sha1, "kept": False, "serials": [], "why": "no serial read"}
    if not os.path.exists(edges_file):
        steps.write_npz(edges_file, **edges.segments(image),
                        quads=np.float32(outlines.outline_quads(image)).reshape(-1, 4, 2))
    read = []
    for lp in solve.shape_variants(lps):
        lp = dict(lp, centre=np.float64(lp["centre"]))
        _, cands, _ = solve.fit_label_photo((lp, edges_dir, text_dir))
        if not cands:
            continue
        fit = cands[solve.round1(cands)]
        exact = [t for t in lp["strings"] if t["kind"] == "exact"]
        read += [t["serial"] for t in solve.strings_on_label(exact, np.linalg.inv(fit["cut_to_photo"]), lp["shape"])]
    read = sorted(set(read))
    return name, {"sha1": sha1, "kept": bool(read), "serials": read,
                  "why": None if read else "serial read, but not on a fitted cartridge"}


def pending(downloaded=DOWNLOADED, record=None):
    """[(folder, file name)] of the downloaded photos not checked yet: in a folder's listing.json (written: the
    download is complete) and there."""
    record = record if record is not None else load(RECORD)
    out = []
    for sub in sorted(os.listdir(downloaded)) if os.path.isdir(downloaded) else []:
        src = os.path.join(downloaded, sub)
        if not os.path.isdir(src):
            continue
        listing = load(os.path.join(src, "listing.json"))
        out += [(sub, n) for n in sorted(listing) if os.path.exists(os.path.join(src, n))
                and not (listing[n].get("checked") or f"{sub}/{n}" in record and record[f"{sub}/{n}"]["kept"])]
    return out


def apply(sub, results, downloaded=DOWNLOADED, today=None):
    """One folder's results: kept photos marked in its listing.json, the others deleted with their entries."""
    today = today or datetime.date.today().isoformat()
    src = os.path.join(downloaded, sub)
    with locked(src):
        listing = load(os.path.join(src, "listing.json"))
        for n, r in results.items():
            if n not in listing:
                continue
            if r["kept"]:
                listing[n]["checked"] = {"date": today, "serials": r["serials"]}
            else:
                if os.path.exists(os.path.join(src, n)):
                    os.remove(os.path.join(src, n))
                listing.pop(n)
        save(os.path.join(src, "listing.json"), listing)


@contextlib.contextmanager
def only_check(downloaded=DOWNLOADED):
    """True while this is the only check running (holding the check lock), False if another one holds it."""
    os.makedirs(downloaded, exist_ok=True)
    with open(os.path.join(downloaded, ".check-lock"), "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def run(workers=4, downloaded=DOWNLOADED, work=WORK):
    """Checks every pending photo; {"kept": n, "deleted": n}, or None if another check is running."""
    with only_check(downloaded) as alone:
        return _run(workers, downloaded, work) if alone else None


def _run(workers, downloaded, work):
    record = load(RECORD)
    todo = pending(downloaded, record)
    if not todo:
        return {"kept": 0, "deleted": 0}
    print(f"check-downloads: checking {len(todo)} downloaded photos", flush=True)
    today = datetime.date.today().isoformat()
    by_folder, counts = {}, {"kept": 0, "deleted": 0}
    jobs = [(f"{sub}/{n}", os.path.join(downloaded, sub, n), work) for sub, n in todo]
    with Pool(workers, initializer=init_worker) as pool:
        for i, (name, r) in enumerate(pool.imap_unordered(check, jobs), 1):
            if r is not None:  # None: gone
                record[name] = {"date": today, **r}
                sub, n = name.split("/", 1)
                by_folder.setdefault(sub, {})[n] = r
                counts["kept" if r["kept"] else "deleted"] += 1
            if i % 50 == 0 or i == len(jobs):
                for s, results in by_folder.items():
                    apply(s, results, downloaded, today)
                by_folder = {}
                with locked(downloaded):
                    save(RECORD, {**load(RECORD), **record})
                print(f"check-downloads: {i} of {len(jobs)} checked ({counts['kept']} kept)", flush=True)
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--watch", action="store_true", help="keep checking new downloads as they come (every WATCH_S s)")
    args = ap.parse_args()
    while True:
        counts = run(args.workers)
        if counts is None:
            if not args.watch:
                print("check-downloads: another check is running (make check-downloads WATCH=1?); nothing done", flush=True)
                break
        elif counts["kept"] or counts["deleted"] or not args.watch:
            print(f"check-downloads: {counts['kept']} kept, {counts['deleted']} deleted (no cartridge with its serial read)", flush=True)
        if not args.watch:
            break
        time.sleep(WATCH_S)


if __name__ == "__main__":
    main()
