import cv2, numpy as np
import print_search, straighten

PX = straighten.PX_PER_MM
CROP = {"x": round((straighten.MARGIN + 0.3) * PX), "y": round((straighten.MARGIN + 0.3) * PX), "w": 41 * PX, "h": 36 * PX,
        "mm": [0.3, 0.3, 41.3, 36.3]}


def art(seed):
    """A made-up print: coloured shapes on paper, at straighten's px/mm, cropped like restore's."""
    rng = np.random.default_rng(seed)
    img = np.full((CROP["h"], CROP["w"], 3), 230, np.uint8)
    for _ in range(120):
        c = tuple(int(v) for v in rng.integers(0, 255, 3))
        x, y = int(rng.integers(0, CROP["w"])), int(rng.integers(0, CROP["h"]))
        if rng.random() < 0.5:
            cv2.circle(img, (x, y), int(rng.integers(8, 60)), c, -1)
        else:
            cv2.rectangle(img, (x, y), (x + int(rng.integers(10, 120)), y + int(rng.integers(10, 120))), c, -1)
    return img


def index_of(images):
    entries = [print_search.print_entry(im, CROP) for im in images]
    desc = np.vstack([e["descriptors"] for e in entries]).astype(np.float32)
    return {"ids": np.array([f"P{i}" for i in range(len(images))]), "shapes": np.array(["dmg"] * len(images)),
            "crops": np.stack([e["crop"] for e in entries]), "fingerprints": np.stack([e["fingerprint"] for e in entries]),
            "points": np.vstack([e["points"] for e in entries]), "descriptors": desc,
            "owner": np.concatenate([np.full(len(e["points"]), j) for j, e in enumerate(entries)]),
            "flann": cv2.flann_Index(desc, print_search.FLANN_PARAMS)}


def photo_of(image, H_mm):
    """The print placed in a 1600 x 1200 photo by H_mm (ink mm -> photo pixels), on a grey table."""
    H = H_mm @ print_search.to_mm(CROP)  # print pixels -> ink mm -> photo
    photo = np.full((1200, 1600, 3), 90, np.uint8)
    warped = cv2.warpPerspective(image, H, (1600, 1200))
    inside = cv2.warpPerspective(np.full(image.shape[:2], 255, np.uint8), H, (1600, 1200)) > 128
    photo[inside] = warped[inside]
    return photo


def test_finds_the_print_and_its_place_in_ink_mm():
    images = [art(s) for s in range(3)]
    H = np.array([[14.0, 2.0, 400], [-1.5, 13.0, 300], [0.0002, 0.0001, 1]])
    places = print_search.search(photo_of(images[1], H), index_of(images))
    assert len(places) == 1
    p = places[0]
    assert p["candidates"][0]["print"] == "P1" and p["candidates"][0]["fingerprint_distance"] < 0.1
    got = np.float32(p["outline"])
    want = cv2.perspectiveTransform(print_search.label_outline("dmg").reshape(-1, 1, 2), H).reshape(-1, 2)
    assert np.abs(got - want).max() < 2  # px


def test_fingerprint_distance():
    a, b = art(1), art(2)
    assert print_search.distance(print_search.fingerprint(a), print_search.fingerprint(a)) == 0
    assert print_search.distance(print_search.fingerprint(a), print_search.fingerprint(b)) > 0.35
