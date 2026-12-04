# print_search: which restored prints a photo shows, and where (identification-service.md).
#
# make search-index builds the index from the published prints (<generated>/publish/prints/, make build), into
# <generated>/search-index/:
#   prints/<print>.npz, one per print: points (KEYPOINTS of its strongest SIFT keypoints, in ink mm: the label's own
#     coordinates, the same for every print of a shape), descriptors (uint8), crop (the print image's area in ink mm:
#     x0, y0, x1, y1, restore's crop), fingerprint (fingerprint()). A print is done again when its file is older than
#     its image or this file.
#   index.npz: all prints' keypoints together (ids, shapes, crops, fingerprints; points, descriptors and the print of
#     each), and flann.bin, the nearest-neighbour index of the descriptors.
#   index.html: the counts.
#
# search(image, index) finds the prints in a photo:
#   1. SIFT on the photo (features.features), every keypoint against the index: each keypoint votes for the prints whose
#      nearest keypoint passes the ratio test against the next print's.
#   2. A homography from ink mm to the photo by RANSAC, for the most voted prints in turn (at most TRIES, while a print
#      has MIN_INLIERS votes); kept if the label it places is convex.
#   3. Fits placing the label at the same place (overlapping by more than SAME_PLACE of the smaller) are one cartridge:
#      a place, its homography the fit with the most inliers. Prints of one design fit the same place in ink mm, so the
#      place's homography holds for all its candidates.
#   4. Every candidate's fingerprint distance: the photo straightened into ink mm by the place's homography against the
#      print's. A place is kept when its best candidate (most inliers) is under FINGERPRINT_CUTOFF.
#   Returns [{shape, homography (ink mm -> photo pixels), outline (the label's corners in the photo), candidates:
#   [{print, inliers, fingerprint_distance}] by inliers}].
#
# Usage: print_search.py [--sample] (builds the index)
#        print_search.py [--sample] PHOTO... (searches, prints JSON)
import argparse, html, json, os, sys, time
import cv2, numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import photos, steps, shapes, features, frozen, restore, straighten

KEYPOINTS = 800     # per print, the strongest (2026-12-02: 800 of a print's found its print for 94 of 102 poor photos, all of them 96)
NEIGHBOURS = 8      # nearest keypoints looked up per photo keypoint
RATIO = 0.8         # a print's nearest keypoint must be this much nearer than the next print's
MIN_INLIERS = 8
TRIES = 200         # most voted prints fitted, at most
SAME_PLACE = 0.5
RANSAC_SHARE = 0.006  # RANSAC's reprojection threshold, a share of the photo's long side
FINGERPRINT_PX_PER_MM = 4
FINGERPRINT_DCT = 16
# Distance between photos of one serial at most 0.33, median 0.09; different serials 0.33 and up, apart from region
# variants of one design (2026-12-03, 578 label photos); the user: slightly under 0.3, to be sure.
FINGERPRINT_CUTOFF = 0.28
FLANN_PARAMS = {"algorithm": 1, "trees": 4}
SEARCH_PARAMS = {"checks": 64}


def to_mm(crop):
    """Print image pixels -> ink mm, for a print cropped from straighten's canvas at restore's crop."""
    s = 1 / straighten.PX_PER_MM
    return np.array([[s, 0, crop["x"] * s - straighten.MARGIN], [0, s, crop["y"] * s - straighten.MARGIN], [0, 0, 1]])


def fingerprint(image, valid=None):
    """Colour pHash: per Oklab channel the sign of the lowest FINGERPRINT_DCT x FINGERPRINT_DCT DCT coefficients (the
    constant one left out) against their median, of the image at 32 x 32. Pixels not valid count as the valid ones' mean."""
    lab = restore.to_oklab(image.astype(np.float32) / 255)
    if valid is None:
        valid = np.ones(lab.shape[:2], bool)
    bits = []
    for ch in range(3):
        x = lab[..., ch].copy()
        x[~valid] = x[valid].mean() if valid.any() else 0
        d = cv2.dct(cv2.resize(x, (32, 32), interpolation=cv2.INTER_AREA))[:FINGERPRINT_DCT, :FINGERPRINT_DCT].ravel()[1:]
        bits.append(d > np.median(d))
    return np.concatenate(bits)


def distance(a, b):
    """The share of fingerprint bits that differ: 0 the same, about 0.5 unrelated."""
    return float(np.mean(a != b))


def print_entry(image, crop):
    """A print's index entry from its restored image (straighten's px/mm) and restore's crop."""
    f = features.features(image, max_keypoints=KEYPOINTS)
    order = np.argsort(-f["responses"])[:KEYPOINTS]
    pts = cv2.perspectiveTransform(f["points"][order].reshape(-1, 1, 2).astype(np.float64), to_mm(crop)).reshape(-1, 2)
    s = FINGERPRINT_PX_PER_MM / straighten.PX_PER_MM
    small = cv2.resize(image, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return {"points": pts.astype(np.float32), "descriptors": f["descriptors"][order], "crop": np.float32(crop["mm"]),
            "fingerprint": fingerprint(small)}


def crops(gen):
    """Print id -> restore's crop: restore's description, else the frozen print's stored one."""
    out = {pid: p["crop"] for pid, p in frozen.load().items() if p.get("crop")}
    d = os.path.join(gen, "restore")
    for f in os.listdir(d) if os.path.isdir(d) else []:
        if f.endswith(".json"):
            c = json.load(open(os.path.join(d, f))).get("crop")
            if c:
                out[f[:-5]] = c
    return out


def do_print(job):
    pid, image_path, crop, out = job
    image = cv2.imread(image_path)
    steps.write_npz(out, **print_entry(image, crop))
    return pid


def build(gen, workers=8):
    pub = os.path.join(gen, "publish")
    published = json.load(open(os.path.join(pub, "index.json")))["prints"]
    out_dir = os.path.join(gen, "search-index")
    os.makedirs(os.path.join(out_dir, "prints"), exist_ok=True)
    crop = crops(gen)
    todo, missing = {}, []
    for pid, p in published.items():
        if not p.get("image"):
            continue
        if pid not in crop:
            missing.append(pid)
            continue
        todo[pid] = (os.path.join(pub, p["image"]), p["shape"])
    steps.remove_orphans(os.path.join(out_dir, "prints"), todo, ".npz")
    jobs = []
    for pid, (img, _) in todo.items():
        out = os.path.join(out_dir, "prints", pid + ".npz")
        if steps.stale(out, __file__) or os.path.getmtime(out) < os.path.getmtime(img):
            jobs.append((pid, img, crop[pid], out))
    steps.run(do_print, jobs, workers, what="prints indexed")
    ids = sorted(todo)
    entries = []
    for pid in ids:  # NpzFile keeps its file open: read it all and close, or thousands of prints run out of handles
        with np.load(os.path.join(out_dir, "prints", pid + ".npz")) as z:
            entries.append({k: z[k] for k in z.files})
    descriptors = np.vstack([e["descriptors"] for e in entries])
    t = time.time()
    flann = cv2.flann_Index(descriptors.astype(np.float32), FLANN_PARAMS)
    flann.save(os.path.join(out_dir, "flann.bin.tmp"))
    os.replace(os.path.join(out_dir, "flann.bin.tmp"), os.path.join(out_dir, "flann.bin"))
    steps.write_npz(os.path.join(out_dir, "index.npz"), ids=np.array(ids), shapes=np.array([todo[i][1] for i in ids]),
                    crops=np.stack([e["crop"] for e in entries]), fingerprints=np.stack([e["fingerprint"] for e in entries]),
                    points=np.vstack([e["points"] for e in entries]), descriptors=descriptors,
                    owner=np.concatenate([np.full(len(e["points"]), j, np.int32) for j, e in enumerate(entries)]))
    n = [len(e["points"]) for e in entries]
    with open(os.path.join(out_dir, "index.html"), "w") as f:
        f.write(f"""<!doctype html><meta charset="utf-8"><title>search-index</title><style>body{{font:14px system-ui;margin:16px}}</style>
<h1>search-index</h1><p>{len(ids)} published prints indexed, {sum(n)} keypoints (at most {KEYPOINTS} a print; fewest {min(n) if n else 0});
the nearest-neighbour index built in {time.time() - t:.0f} s.</p>
<p>{len(missing)} published prints left out, no crop known: {html.escape(', '.join(missing[:50]))}</p>""")
    print(f"{len(ids)} prints, {sum(n)} keypoints; page: {os.path.join(out_dir, 'index.html')}")


def load_index(gen):
    d = os.path.join(gen, "search-index")
    z = np.load(os.path.join(d, "index.npz"))
    index = {k: z[k] for k in z.files}
    index["descriptors"] = index["descriptors"].astype(np.float32)
    index["flann"] = cv2.flann_Index()
    index["flann"].load(index["descriptors"], os.path.join(d, "flann.bin"))
    index["first"] = np.r_[0, np.cumsum(np.bincount(index["owner"], minlength=len(index["ids"])))]
    return index


def label_outline(shape):
    w, h = shapes.LABEL_MM[shape]
    return np.float32([[0, 0], [w, 0], [w, h], [0, h]])


def search(image, index):
    f = features.features(image)
    qp, qd = f["points"], f["descriptors"].astype(np.float32)
    if len(qd) < MIN_INLIERS:
        return []
    nn, dist = index["flann"].knnSearch(qd, NEIGHBOURS, params=SEARCH_PARAMS)
    dist = np.sqrt(dist)
    owner = index["owner"][nn]
    votes = {}  # print -> [(photo keypoint, index keypoint)]
    for n in range(len(qd)):
        seen = {}
        for m in range(NEIGHBOURS):
            seen.setdefault(owner[n, m], []).append(m)
        for j, ms in seen.items():
            second = dist[n, ms[1]] if len(ms) > 1 else dist[n, -1]
            if dist[n, ms[0]] < RATIO * second:
                votes.setdefault(j, []).append((n, nn[n, ms[0]]))
    h, w = image.shape[:2]
    scale = 400 / max(w, h)  # places compared on a mask this size
    fits = []
    for j in sorted(votes, key=lambda j: -len(votes[j]))[:TRIES]:
        v = votes[j]
        if len(v) < MIN_INLIERS:
            break
        H, mask = cv2.findHomography(index["points"][[b for _, b in v]], qp[[a for a, _ in v]], cv2.RANSAC,
                                     RANSAC_SHARE * max(w, h))
        if H is None or mask.sum() < MIN_INLIERS:
            continue
        shape = str(index["shapes"][j])
        outline = cv2.perspectiveTransform(label_outline(shape).reshape(-1, 1, 2), H).reshape(-1, 2)
        if not np.isfinite(outline).all() or cv2.contourArea(outline) <= 0 or not cv2.isContourConvex(outline):
            continue
        m = np.zeros((int(h * scale) + 1, int(w * scale) + 1), np.uint8)
        cv2.fillConvexPoly(m, np.int32(outline * scale), 1)
        if m.sum():
            fits.append({"j": j, "inliers": int(mask.sum()), "H": H, "shape": shape, "outline": outline, "mask": m})
    fits.sort(key=lambda f: -f["inliers"])
    places = []
    for fit in fits:
        for p in places:
            if (fit["mask"] & p[0]["mask"]).sum() > SAME_PLACE * min(fit["mask"].sum(), p[0]["mask"].sum()):
                p.append(fit)
                break
        else:
            places.append([fit])
    out = []
    for p in places:
        H = p[0]["H"]
        cands = []
        for fit in p:
            x0, y0, x1, y1 = index["crops"][fit["j"]]
            s = FINGERPRINT_PX_PER_MM
            to_canvas = np.array([[s, 0, -x0 * s], [0, s, -y0 * s], [0, 0, 1]]) @ np.linalg.inv(H)  # photo -> fingerprint image
            size = (max(1, round((x1 - x0) * s)), max(1, round((y1 - y0) * s)))
            straight = cv2.warpPerspective(image, to_canvas, size, flags=cv2.INTER_AREA)
            valid = cv2.warpPerspective(np.full((h, w), 255, np.uint8), to_canvas, size) > 128
            cands.append({"print": str(index["ids"][fit["j"]]), "inliers": fit["inliers"],
                          "fingerprint_distance": round(distance(fingerprint(straight, valid), index["fingerprints"][fit["j"]]), 3)})
        if cands[0]["fingerprint_distance"] < FINGERPRINT_CUTOFF:
            out.append({"shape": p[0]["shape"], "homography": H.tolist(), "outline": p[0]["outline"].round(1).tolist(),
                        "candidates": cands})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("photos", nargs="*", help="photos to search; none: build the index")
    args = ap.parse_args()
    gen = photos.generated(args.sample)
    if not args.photos:
        build(gen, args.workers)
        return
    index = load_index(gen)
    for path in args.photos:
        t = time.time()
        places = search(photos.load(path), index)
        print(json.dumps({"photo": path, "seconds": round(time.time() - t, 2), "places": places}))


if __name__ == "__main__":
    main()
