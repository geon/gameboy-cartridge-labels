# restore: an image of every print from its label photos, into <generated>/restore/:
#   <print>.avif: the restored print at straighten's PX_PER_MM, cropped to its family's cut (cuts.crop: the median of
#     each side of the stickers' cuts found by straighten, INSET mm inward, whole pixels; the same for every print of
#     the family; the inset only because the label photos' pixels there aren't reliable, see cuts.py: the ideal crop is
#     the whole canonical label, shapes.LABEL_MM); its colours scaled so its paper is white (see paper_white) where paper is found, else the label
#     photos' evened to their median (the user: one image per print)
#   <print>.json: {"crop" (cuts.crop's: x, y, w, h px in the straightened images, mm), "keys" (its label photos used),
#     "approximate" (those of them with an approximate cut), "screen_peaks" (how many print-screen peaks descreen removed),
#     "bands" (how many label photos count in each band, finest first), "paper" (the paper's colour found, or null)}
# The label photos: the print's own only, poor fits left out (solve.poor_fit); a print with fewer than MIN_PHOTOS of
# them, or fewer than MIN_PRECISE that aren't approximate cuts (solve.approximate_cut), gets no image (the user,
# 2026-11-12: only prints of three or more label photos restored; one used as it is and two averaged were removed).
# An approximate cut's label photo counts only APPROXIMATE_INSET mm further inside its cut (the cut found by
# straighten around the nested fit's: 0.16 mm from it at the median, 0.41 at 90 %, against 0.04 and 0.14 for the edge
# models' cuts; the edge models moved the nested fit's label 0.49 mm at the median, 1.31 at 90 %): 0.3 mm in all (the
# user, 2026-11-29; was 1.3 until then, 1 mm more than cuts.INSET's 0.3, two unmeasured margins: on AGB-FSMJ-JPN-1-jeff
# only its one precise cut reached the text 1 mm from the top edge, and the coarse bands there came from the
# approximate cuts' filled pixels, blurring it). (Pooling the
# label photos of the family's other prints where they matched the print's own was removed, 2026-11-11: the user found
# it very broken.) Each straightened label photo's colours evened per channel to the
# median of the print's own (a scale and offset), then split into frequency bands in Oklab (a Laplacian pyramid, halving until
# the image is under 8 px across). Per band and pixel, a label photo counts unless the band is finer than its own
# photo's resolution (the fit's photo pixels per mm), its straightened image is empty there (off the photo), it lies
# outside its own sticker's cut moved cuts.INSET mm inward (plastic, and the highlight or shadow on the cut's edge); in
# coarser bands, a pixel partly where it counts counts by the part (its weight). Outside where it counts, each is filled
# from its nearest pixel that counts before it's split into bands (so neither black nor plastic leaks into the coarse
# bands). Before combining, the label photos are registered finely at full resolution (register), on their straightened
# images; each is then drawn straight from its original photo through straighten's pose, the registration and the flow
# together (from_photo), resampled once (the user, 2026-12-18: the straightened image had been resampled bilinearly
# and stored as AVIF before restore resampled it again; on 8 prints the restored image's fine detail rose 4-18 %, 5 %
# slower). Combined per band by
# the weighted median (weighted_median).
# (Was, until 2026-11-25: in coarser bands only where the whole pixel counts. At a label's edge, where few label photos
# reach it (approximate cuts stop 1 mm further in), no band pixel 0.8-1.6 mm tall was whole there, so those bands had no
# detail; the coarsest band's blur of the design 1-3 mm in was no longer cancelled by them and showed as a coloured
# smear along the edge (the user: AGB-AEVE-USA-ivan, its photos black at the edge).)
# (Tried: weighting by each band's local energy, as in focus stacking, with Tukey's biweight: the user found the plain
# median removes noise better; noise and dirt have high local energy too. To experiment with later: energy only to
# leave out clearly blurred regions. Tried 2026-11-15: before the median, each label photo's band fitted per Oklab
# channel to the band's median where both count (photo ≈ g · median, the residual + an offset), divided by g, capped
# 0.5-2x; gains 0.7-1.3 in the fine bands, ±5 % in the coarse; on 20 prints chosen to show it most (few label photos
# of mixed resolution and sources) the user found the difference imperceptible: not worth doing. Test script:
# generated/band-gain/make.py.)
# The area worked on is the crop grown by EXPAND_MM on every side (within straighten's canvas): each label photo
# loaded, registered, evened and combined there, and the restored print cut to the crop only at the end, before the
# paper white (the user, 2026-11-29: there are usable pixels outside the crop, inside a label photo's own cut; cut to
# the crop first, they were lost, the crop's edge was a mirrored border to the pyramid, and registration's warp pulled
# black, invalid pixels in across it). Registration compares only pixels inside each label photo's own cut (its valid
# mask; evened_gray).
# Last, after the paper white, the print screen (halftone) removed from the restored print (src/descreen.py: a notch at
# the screen's peaks, then a 1.5 px weighted median; the user, 2026-11-14: on the restored print, not on each label
# photo before).
# A frozen print (src/frozen.py) isn't restored: its image is the one frozen (publish copies it); with --redo-frozen
# (make all REDO_FROZEN=1, after solve refined their poses) every frozen print is restored as an open one (this run's
# crop: the poses moved) and its frozen image replaced (frozen.refreeze); one too few label photos to restore keeps its. Nor is an open print of a serial and tag some frozen print has (the user,
# 2026-11-23: the frozen one is done; review-prints' Same serial tab hides them too); an untagged open print is held
# back by any frozen print of its serial.
# Done again only when its inputs changed (inputs_key, kept in its .json as "inputs"): the code of this file, cuts.py
# and descreen.py, and the print's own job (its shape, crop, whether joined, and per label photo used: its key, pixels
# per mm, whether an approximate cut, and its straightened image's and cut's modification time and size). (Was, until
# 2026-11-26: when the image was older than those files, prints.json or solve.json; any new photo rewrites those two,
# so every print was restored again on every run.)
# Usage: restore.py [--sample] [--workers N]
import argparse, hashlib, html, json, os, sys, warnings
import cv2, numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import photos, steps, straighten, shapes, cuts, descreen, frozen, prints as prints_step
from scipy import ndimage

QUALITY = 90
MIN_PHOTOS = 3         # a print with fewer label photos isn't restored
MIN_PRECISE = 1        # nor one with no label photo that isn't an approximate cut (2 until 2026-11-28: lowered by the user)
APPROXIMATE_INSET = 0.2  # mm, an approximate cut moved this much further inward than cuts.INSET (0.3 mm in all)
MAX_PHOTOS = 30        # the sharpest kept, if a print has more
EXPAND_MM = 2.0        # mm around the crop worked on (registered, combined), cut off at the end (the user, 2026-11-29)


# sRGB <-> Oklab (Björn Ottosson's), on float images in 0..1 (BGR in and out, as OpenCV's)
_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])


def to_oklab(bgr):
    rgb = bgr[..., ::-1]
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    lms = np.cbrt(lin @ _M1.T)
    return (lms @ _M2.T).astype(np.float32)


def from_oklab(lab):
    lms = (lab @ np.linalg.inv(_M2).T) ** 3
    lin = np.clip(lms @ np.linalg.inv(_M1).T, 0, 1)
    rgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    return rgb[..., ::-1].astype(np.float32)


def pyramid(img):
    """A Laplacian pyramid: [band 0 (finest), ..., the residual]."""
    levels, cur = [], img
    while min(cur.shape[:2]) >= 16:
        down = cv2.pyrDown(cur)
        up = cv2.pyrUp(down, dstsize=(cur.shape[1], cur.shape[0]))
        levels.append(cur - up)
        cur = down
    levels.append(cur)
    return levels


def collapse(levels):
    cur = levels[-1]
    for band in reversed(levels[:-1]):
        cur = cv2.pyrUp(cur, dstsize=(band.shape[1], band.shape[0])) + band
    return cur


def even_to(img, ref, valid):
    """img's colours evened per channel to ref (a scale and offset, fitted on valid pixels, the best 80 %)."""
    out = img.copy()
    for c in range(3):
        x, y = img[..., c][valid], ref[..., c][valid]
        if len(x) < 100:
            continue
        A = np.c_[x, np.ones_like(x)]
        coef = np.linalg.lstsq(A, y, rcond=None)[0]
        r = np.abs(A @ coef - y)
        ok = r <= np.percentile(r, 80)  # <=: with residuals all zero (a photo evened to itself), < kept none
        coef = np.linalg.lstsq(A[ok], y[ok], rcond=None)[0]
        out[..., c] = img[..., c] * coef[0] + coef[1]
    return np.clip(out, 0, 1)


# Fine registration at full resolution: solve aligns a print's label photos by their pixels at 5 px/mm, which leaves
# 0.4-1.8 px (at 20 px/mm) between them, most at the label's top and bottom, enough to blur small text in a median.
# Each label photo (lighting-evened gray) is aligned to the print's median by a homography (ECC), the median rebuilt,
# REGISTER_ROUNDS times; then by a smooth local correction: dense optical flow (DIS) against the median, in FLOW_ROUNDS
# rounds, each against the median rebuilt, smoothed over that round's mm and limited to its px, so a gentle bend or
# lens distortion is followed, not a detail (dirt isn't pulled into place). (Was, until 2026-11-26: one round at 2 mm;
# 0.5-2 px were left between the label photos, varying over about 5 mm, most along the label's top: AGB-AFXP-EUR-tess.)
# A print joined across families (by the user in review-prints, or by the prints step) has label photos posed by separate
# fits, up to about 1 mm (20 px) apart: each is first shifted onto the one with the most of the label on it by phase
# correlation (accepted when its peak is at least COARSE_RESPONSE and the shift at most COARSE_MAX_MM).
REGISTER_ROUNDS = 2
COARSE_RESPONSE = 0.05
COARSE_MAX_MM = 3.0
FLOW_ROUNDS = [(2.0, 3.0), (1.0, 3.0), (0.5, 2.0)]  # (smoothed over mm, limited to px)


def evened_gray(img, valid):
    """The label photo's lightness for registering: evened to its local mean and spread (over about 0.5 mm), both from
    its valid pixels only (inside its own cut: plastic and the black beyond the photo mustn't sway them), 0 elsewhere.
    (Until 2026-11-29 the local mean and spread took in the pixels outside the cut too.)"""
    g = cv2.cvtColor((img * 255).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    P = straighten.PX_PER_MM
    v = valid.astype(np.float32)
    blur = lambda x: cv2.GaussianBlur(x, (0, 0), P / 2)
    share = np.maximum(blur(v), 1e-6)
    m = blur(g * v) / share
    s = np.sqrt(blur((g - m) ** 2 * v) / share) + 2
    return np.where(valid, (g - m) / s, 0).astype(np.float32)


WARP_INTERPOLATION = cv2.INTER_LANCZOS4


def warp(img, M, flow=None, nearest=False, interpolation=None):
    """img resampled once: out(x) = img(M (x + flow(x))) (M: out px -> img px). One resampling, with a sharp kernel:
    a homography and then the flow, each bilinear, had softened every label photo (DMG-KYJ's sharpest: 0.57 -> 0.38 of
    its detail measure) and so every restored print."""
    h, w = img.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    if flow is not None:
        gx, gy = gx + flow[..., 0], gy + flow[..., 1]
    pts = cv2.perspectiveTransform(np.dstack([gx, gy]).reshape(-1, 1, 2).astype(np.float64), np.float64(M)).reshape(h, w, 2)
    inter = cv2.INTER_NEAREST if nearest else (interpolation if interpolation is not None else WARP_INTERPOLATION)
    return cv2.remap(img, pts[..., 0].astype(np.float32), pts[..., 1].astype(np.float32), inter,
                     borderMode=cv2.BORDER_CONSTANT, borderValue=0)


ECC_CRITERIA = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)


def homography_to(ref, gray, valid, M):
    """M refined (ECC) so gray, warped by it, lies on ref; M as it was if ECC fails."""
    try:
        return cv2.findTransformECC(ref, gray, M, cv2.MOTION_HOMOGRAPHY, ECC_CRITERIA, valid, 5)[1]
    except cv2.error:
        return M


FLOW_CLEAR_PX = 8  # the optical flow's patch size (DIS medium): flow this near an edge of where both count is left out


def flow_to(ref, gray, smooth_mm, max_px, where):
    """A smooth local correction of gray onto ref (ref px -> where it is in gray): optical flow, smoothed over
    smooth_mm, limited to max_px. Only the flow found where (both images inside a label photo's cut, FLOW_CLEAR_PX
    clear of its edge) counts in the smoothing: elsewhere it's the flow of the 0 outside, or of the mask's edge, not of
    the label; where none counts nearby, no correction."""
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    to8 = lambda x: np.clip(x * 40 + 128, 0, 255).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (2 * FLOW_CLEAR_PX + 1, 2 * FLOW_CLEAR_PX + 1))
    wgt = cv2.erode(where.astype(np.uint8), k).astype(np.float32)
    sigma = smooth_mm * straighten.PX_PER_MM
    share = cv2.GaussianBlur(wgt, (0, 0), sigma)
    flow = cv2.GaussianBlur(dis.calc(to8(ref), to8(gray), None) * wgt[..., None], (0, 0), sigma)
    flow = np.where(share[..., None] > 1e-3, flow / np.maximum(share, 1e-3)[..., None], 0)
    mag = np.linalg.norm(flow, axis=2, keepdims=True)
    return (flow * np.minimum(1, max_px / np.maximum(mag, 1e-6))).astype(np.float32)


def composed(flow, more):
    """The flow of more and then flow, as one: out(x) = flow's (x + more(x))."""
    h, w = flow.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return more + cv2.remap(flow, gx + more[..., 0], gy + more[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def coarse_shifts(grays, valids):
    """Per label photo, a translation (as a homography: out px -> its px) putting it on the one with the most valid
    pixels (phase correlation), or none where the correlation is weak or the shift too large."""
    ref = int(np.argmax([v.sum() for v in valids]))
    window = cv2.createHanningWindow(grays[ref].shape[::-1], cv2.CV_32F)
    Ms = []
    for i, g in enumerate(grays):
        M = np.eye(3, dtype=np.float32)
        if i != ref:
            (dx, dy), response = cv2.phaseCorrelate(grays[ref] * window, g * window)
            if response >= COARSE_RESPONSE and np.hypot(dx, dy) <= COARSE_MAX_MM * straighten.PX_PER_MM:
                M[0, 2], M[1, 2] = dx, dy
        Ms.append(M)
    return Ms


_photo_paths = None


def photo_path(key):
    """The original photo of a label photo (key: <SHA-1>@x,y), or None."""
    global _photo_paths
    if _photo_paths is None:
        _photo_paths = photos.all_photos()
    return _photo_paths.get(key.split("@")[0])


def from_photo(photo, photo_to_ink, shape, origin, size, M, flow, photo_per_mm):
    """The label photo drawn into the registered area straight from its original photo, resampled once: out px x ->
    x + flow(x) -> M (the straightened area's px) -> + origin (the straightened canvas's px) -> ink mm -> photo px. Where
    the photo has more pixels per mm than straighten's, drawn at up to 3 times that and shrunk (as straighten does), so
    it isn't aliased. BGR 0..1."""
    w, h = size
    _, px_to_mm = straighten.canvas(shape)
    T = np.array([[1, 0, origin[0]], [0, 1, origin[1]], [0, 0, 1.0]])
    H = np.linalg.inv(np.float64(photo_to_ink)) @ px_to_mm @ T @ np.float64(M)
    ss = int(np.clip(np.ceil(photo_per_mm / straighten.PX_PER_MM), 1, 3))
    u = (np.arange(w * ss, dtype=np.float32) + 0.5) / ss - 0.5
    v = (np.arange(h * ss, dtype=np.float32) + 0.5) / ss - 0.5
    gx, gy = np.meshgrid(u, v)
    if flow is not None:
        fl = cv2.remap(flow, gx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) if ss > 1 else flow
        gx, gy = gx + fl[..., 0], gy + fl[..., 1]
    d = H[2, 0] * gx + H[2, 1] * gy + H[2, 2]
    px = ((H[0, 0] * gx + H[0, 1] * gy + H[0, 2]) / d).astype(np.float32)
    py = ((H[1, 0] * gx + H[1, 1] * gy + H[1, 2]) / d).astype(np.float32)
    big = cv2.remap(photo, px, py, WARP_INTERPOLATION, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    out = cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA) if ss > 1 else big
    return np.clip(out.astype(np.float32) / 255, 0, 1)


def register(entries, joined=False):
    """A print's own label photos (image, valid, px/mm, original or None) aligned to their median: a homography each,
    then a smooth local correction. joined: a print joined across families: first coarse_shifts. Each found on the
    straightened image, then drawn from its original photo (original: (path, photo_to_ink, shape, origin)) where
    there is one, else from the straightened image."""
    valids = [e[1].astype(np.uint8) for e in entries]
    grays = [evened_gray(e[0], v > 0) for e, v in zip(entries, valids)]
    Ms = coarse_shifts(grays, valids) if joined else [np.eye(3, dtype=np.float32) for _ in entries]
    for _ in range(REGISTER_ROUNDS):
        ref = np.median(np.stack([warp(g, M) for g, M in zip(grays, Ms)]), 0)
        Ms = [homography_to(ref, g, v, M) for g, v, M in zip(grays, valids, Ms)]
    flows = [np.zeros(g.shape + (2,), np.float32) for g in grays]
    for smooth_mm, max_px in FLOW_ROUNDS:
        cur = [warp(g, M, f) for g, M, f in zip(grays, Ms, flows)]
        cur_valid = [warp(v, M, f, nearest=True) > 0 for v, M, f in zip(valids, Ms, flows)]
        ref = np.median(np.stack(cur), 0)
        ref_valid = np.sum(cur_valid, 0) * 2 > len(cur_valid)   # the median's: where most label photos count
        flows = [composed(f, flow_to(ref, c, smooth_mm, max_px, cv & ref_valid)) for f, c, cv in zip(flows, cur, cur_valid)]
    def drawn(e, M, f):
        if e[3] is None:
            return warp(e[0], M, f)
        path, photo_to_ink, shape, origin = e[3]
        photo = photos.load(path)  # one at a time: a print's originals together would fill the memory
        if photo is None:
            return warp(e[0], M, f)
        return from_photo(photo, photo_to_ink, shape, origin, e[0].shape[1::-1], M, f, e[2])
    return [(drawn(e, M, f), warp(e[1].astype(np.uint8), M, f, nearest=True) > 0, e[2])
            for e, M, f in zip(entries, Ms, flows)]


# A photo counts in band k only from FINEST_SHARE of the pixels per mm the band holds (straighten's / 2^k). (Was, until
# 2026-11-26: down to half of it, rounded down; AGB-AFXP-EUR-tess: 7 of 10 label photos of 10.7-17.5 px/mm counted
# in the finest band, little detail there, and outvoted the 3 sharp ones in the median.) Only where some label photo of
# the print reaches the band: the bands finer than every one's are filled by the best resolved (their finest band
# taken as 0), as there's nothing sharper for them to outvote (the user, 2026-11-30: DMG-BA-FAH-karl, three label
# photos of 13.5-14 px/mm, none in band 0, came out blurrier than each photo).
FINEST_SHARE = 0.8


def finest_band(photo_px_per_mm):
    """The finest band (0 = straighten's full resolution) a photo with this many pixels per mm carries: band k holds
    detail about 2^k pixels of straighten's across, which needs at least FINEST_SHARE as many of the photo's per mm."""
    ratio = FINEST_SHARE * straighten.PX_PER_MM / max(photo_px_per_mm, 1e-6)
    return max(0, int(np.ceil(np.log2(max(ratio, 1.0)) - 1e-9)))


# Local sharpness: a label photo blurred in places (out of focus, motion, a soft lens corner) has little detail there in
# the fine bands, and the median of crisp and blurred photos is soft (DMG-KYJ: six label photos of 16-44 px/mm, all
# counting in the finest band by their resolution, two of them clearly soft). Per band and pixel, a label photo's
# local detail is its band's lightness magnitude averaged over SHARP_MM; it counts only where that is at least
# SHARP_SHARE of the second most detailed label photo's there (the second: dirt or noise on one photo has detail too,
# and mustn't push the others out). Only to leave out what's clearly blurred, never to favour the most detailed (the
# energy-weighted median favoured noise and dirt). With two, which is blurred and which is dirty can't be told; so
# per pixel, a label photo is left out only where three or more still count (a
# watermark on one of three came through where the softest was left out: 1b32d2a69c…_68_34, 2026-11-10).
SHARP_MM = 1.0
SHARP_SHARE = 0.8  # was 0.5 until 2026-11-26 (with FLOW_ROUNDS and FINEST_SHARE: sharper on 20 popular prints, the
                   # user; 0.9, and 0.9 ramped to 0.5 in the coarsest band, were tried: 0.8 looked best)


def sharp_enough(L, counts, lv):
    """n x H x W: whether each label photo is sharp enough at each pixel of band lv (L: the band's lightness; counts:
    where each label photo counts at all)."""
    sigma = max(1.0, SHARP_MM * straighten.PX_PER_MM / 2 ** lv)
    detail = np.stack([cv2.GaussianBlur(np.abs(l).astype(np.float32), (0, 0), sigma) for l in L]) * counts
    second = np.sort(detail, axis=0)[-2]
    return detail >= SHARP_SHARE * second


def weighted_median(vals, W):
    """Per pixel and channel, the median of vals (n x H x W x C) weighted by W (n x H x W); where two halves weigh
    the same, the mean of the values on either side (so equal weights give np.median's). 0 where nothing weighs."""
    order = np.argsort(vals, axis=0)
    v = np.take_along_axis(vals, order, 0)
    w = np.take_along_axis(np.broadcast_to(W[..., None], vals.shape), order, 0)
    cum = np.cumsum(w, 0)
    half = cum[-1:] / 2
    eps = 1e-6 * np.maximum(cum[-1:], 1e-12)
    lo = np.minimum((cum < half - eps).sum(0, keepdims=True), len(vals) - 1)
    hi = np.minimum((cum <= half + eps).sum(0, keepdims=True), len(vals) - 1)
    # hi past lo only on a tie; skip zero-weight values there
    hi = np.maximum(hi, lo)
    out = (np.take_along_axis(v, lo, 0) + np.take_along_axis(v, hi, 0))[0] / 2
    return np.where(cum[-1] > 0, out, 0)


# Damage (a marker scribble, a sticker, glare) on one label photo is outvoted by the median in the coarse bands, but
# its edges are sharp: in the finer bands, where fewer label photos count (by their resolution and sharpness), they came
# through as its outline (the user, 2026-12-06: DMG-WL-USA-beth, a scribble on a5f57f63c7…@36,58). So the bands are
# combined coarsest first, and after each band from DAMAGE_FROM_LEVEL up, a label photo whose low frequencies (those
# bands and coarser, collapsed) lie at least DAMAGE_DE (Oklab distance) from the restored print's, and DAMAGE_SHARE times
# the median label photo's distance there, is damaged there: left out of every finer band, DAMAGE_GROW_MM around it.
DAMAGE_FROM_LEVEL = 2  # band 2: 4 px of straighten's across; finer ones differ by sharpness and registration too
DAMAGE_DE = 0.15       # DMG-WL-USA-beth: the scribble up to 0.54, the rest of that label photo under 0.10 (99.9 %)
DAMAGE_SHARE = 3.0
DAMAGE_GROW_MM = 0.3


def damaged(lows, low, W):
    """n x H x W: where each label photo (its low frequencies lows, n x H x W x 3) is damaged against the restored
    print's (low), among those that count (W > 0)."""
    dist = np.linalg.norm(lows - low[None], axis=-1)
    counting = W > 0
    with warnings.catch_warnings():  # all-NaN where none counts
        warnings.simplefilter("ignore", RuntimeWarning)
        typical = np.nan_to_num(np.nanmedian(np.where(counting, dist, np.nan), 0))
    return counting & (dist >= DAMAGE_DE) & (dist >= DAMAGE_SHARE * typical[None])


def grown(mask, lv):
    """mask grown by DAMAGE_GROW_MM at band lv's size."""
    r = int(np.ceil(DAMAGE_GROW_MM * straighten.PX_PER_MM / 2 ** lv))
    if not mask.any() or r < 1:
        return mask
    return cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))) > 0


def filled(img, where):
    """img with the pixels outside where set to their nearest pixel inside (img as it is if where is empty)."""
    if where.all() or not where.any():
        return img
    idx = ndimage.distance_transform_edt(~where, return_distances=False, return_indices=True)
    return img[idx[0], idx[1]]


def restore_print(job):
    """Restores one print: (print id, the result's description)."""
    pid, shape, own, px_per_mm, approximate, crop, joined, out_base = job
    P = straighten.PX_PER_MM
    x0, y0, w, h = crop["x"], crop["y"], crop["w"], crop["h"]
    size, px_to_mm = straighten.canvas(shape)
    # the area worked on: the crop grown by EXPAND_MM (within the canvas); the result cut to the crop at the end
    e = int(round(EXPAND_MM * P))
    ex0, ey0 = max(0, x0 - e), max(0, y0 - e)
    ex1, ey1 = min(size[0], x0 + w + e), min(size[1], y0 + h + e)

    def load(key, path):  # (image 0..1 BGR cropped, valid mask, px/mm) or None
        img = cv2.imread(path)
        if img is None:
            return None
        valid = img.max(2) > 1    # straighten's border outside the photo is black
        cut = straighten.load_cut(os.path.dirname(os.path.dirname(path)), key)
        if cut is not None:
            valid &= cuts.mask(cut, shape, size, px_to_mm, cuts.INSET + (APPROXIMATE_INSET if key in approximate else 0))
        img = img[ey0:ey1, ex0:ex1].astype(np.float32) / 255
        return img, valid[ey0:ey1, ex0:ex1], px_per_mm.get(key, P), original(key, path)

    def original(key, path):  # (the original photo's path, the photo_to_ink its straightened image was drawn by, shape, origin) or None
        try:
            photo_to_ink = json.load(open(straighten.drawn_file(path)))["photo_to_ink"]
        except (OSError, ValueError, KeyError):
            return None
        p = photo_path(key)
        return (p, photo_to_ink, shape, (ex0, ey0)) if p else None

    loaded = [(k, load(k, path)) for k, path in own]
    loaded = [(k, e) for k, e in loaded if e is not None]
    if len(loaded) < MIN_PHOTOS or sum(k not in approximate for k, _ in loaded) < MIN_PRECISE:
        return pid, None
    if len(loaded) > MAX_PHOTOS:
        loaded = sorted(loaded, key=lambda ke: -ke[1][2])[:MAX_PHOTOS]
    own_keys = [k for k, _ in loaded]
    entries = register([e for _, e in loaded], joined)
    ref = np.median(np.stack([e[0] for e in entries]), 0)
    evened = [even_to(e[0], ref, e[1]) for e in entries]
    valids = [e[1] for e in entries]
    pyrs = [pyramid(to_oklab(filled(img, v))) for img, v in zip(evened, valids)]
    levels = len(pyrs[0])
    # the finest band each counts in; the best resolved fill the bands no label photo reaches (see finest_band)
    finest = [finest_band(e[2]) for e in entries]
    finest = [0 if f == min(finest) else f for f in finest]
    # coarsest band first: a label photo damaged in the coarser bands is left out of the finer ones there (see damaged)
    out_levels, counts = [None] * levels, [0] * levels
    low = None                                  # the restored print's low frequencies so far (the bands done, collapsed)
    lows = [None] * len(pyrs)                   # each label photo's, the same bands
    damage = [None] * len(pyrs)                 # where each is damaged in a coarser band (at the band done's size)
    for lv in reversed(range(levels)):
        vals = np.stack([p[lv] for p in pyrs])                                   # n x H x W x 3
        hh, ww = vals.shape[1:3]
        weights = []
        for i, (e, f) in enumerate(zip(entries, finest)):
            # where it counts (on the photo, inside its cut): by the part of the pixel that does
            wgt = cv2.resize(e[1].astype(np.float32), (ww, hh), interpolation=cv2.INTER_AREA)
            wgt[wgt < 1e-3] = 0
            if lv < levels - 1 and lv < f:
                wgt[:] = 0
            if damage[i] is not None:
                damage[i] = cv2.resize(damage[i].astype(np.uint8), (ww, hh), interpolation=cv2.INTER_NEAREST) > 0
                wgt[grown(damage[i], lv)] = 0
            weights.append(wgt)
        W = np.stack(weights)
        if lv < levels - 1:
            sharp = W * sharp_enough(vals[..., 0], W > 0, lv)
            # only where three or more still count: with two left, the dirty one isn't outvoted (a watermark on one
            # of three came through at half strength where the third, softest, was left out)
            W = np.where(((sharp > 0).sum(0) >= 3)[None], sharp, W)
        total = W.sum(0)
        counts[lv] = int(np.median((W > 0).sum(0)))
        est = weighted_median(vals, W)
        # where nothing counts in this band (finer than every photo): no detail
        est = np.where((total > 1e-12)[..., None], est, 0 if lv < levels - 1 else vals.mean(0))
        out_levels[lv] = est.astype(np.float32)
        up = lambda img: img if lv == levels - 1 else cv2.pyrUp(img, dstsize=(ww, hh))
        low = up(low) + est if low is not None else est
        lows = [up(l) + p[lv] if l is not None else p[lv].copy() for l, p in zip(lows, pyrs)]
        if lv >= DAMAGE_FROM_LEVEL:
            for i, d in enumerate(damaged(np.stack(lows), low, W)):
                damage[i] = d if damage[i] is None else damage[i] | d
    result = np.clip(from_oklab(collapse(out_levels)), 0, 1)[y0 - ey0:y0 - ey0 + h, x0 - ex0:x0 - ex0 + w]
    paper, white = paper_white(result)
    final, screen = descreen.descreen(to_oklab(white if white is not None else result))
    write_avif(out_base + ".avif", np.clip(from_oklab(final), 0, 1))
    for old in (out_base + "-median.avif", out_base + "-paper.avif"):
        if os.path.exists(old):
            os.remove(old)
    return pid, {"crop": crop, "keys": own_keys, "approximate": [k for k in own_keys if k in approximate], "bands": counts,
                 "paper": None if paper is None else [round(float(v), 3) for v in paper], "screen_peaks": len(screen)}


def canonical_crop(shape):
    """The canonical label at ink coordinates' origin, as cuts.crop gives a crop (when no cut was found at all)."""
    P, M = straighten.PX_PER_MM, straighten.MARGIN
    lw, lh = shapes.LABEL_MM[shape]
    x, y = int(round(M * P)), int(round(M * P))
    return {"x": x, "y": y, "w": int(round(lw * P)), "h": int(round(lh * P)), "mm": [0.0, 0.0, lw, lh]}


def write_avif(path, img):
    tmp = path + ".tmp.avif"
    cv2.imwrite(tmp, (np.clip(img, 0, 1) * 255).round().astype(np.uint8), [cv2.IMWRITE_AVIF_QUALITY, QUALITY])
    os.replace(tmp, path)


# Paper white: the paper is the restored image's brightest near-neutral pixels (Oklab chroma under PAPER_CHROMA, in the
# top PAPER_TOP of the lightness among those), at least PAPER_MIN_TOP of the label, their median lightness at least
# PAPER_LIGHT; each channel scaled in linear light so the paper at its PAPER_WHITE quantile of lightness becomes white:
# only the brightest of the paper clips (the user: the paper's median made white, 5 % over, clipped far too much). A
# label with too little near-neutral area (PAPER_MIN) or such paper isn't done. The top tenth, not half (2026-11-10):
# halftoned greys and tints aren't resolved into dots at this resolution, so a dark label's near-neutral pixels are
# mostly mid greys, and their lighter half was no paper (832 of 5589 prints got none; AGB-BRKE-USA's white came out at
# 84 %, the user's 85 % by hand).
# Black point, likewise (the user: the printed solid black's texture crushed, that's the point): the ink is the
# near-neutral pixels darker than INK_MAX lightness, at least INK_MIN of the label; black is where their histogram's
# peak falls to half its height on its light side (the solid black's texture, crushed), but at most INK_ABOVE_DARKEST
# above their INK_BLACK quantile (a peak well above the darkest ink is a grey: DMG-NM-NOE was too dark), the colour of
# the ink at that lightness (or its neutral grey if none is), taken off per channel in linear light so the black is
# neutral too. A label with too little such ink keeps its blacks as they are. (Tried: a cap at 15 % sRGB: no gain on
# clean labels, too little on glary ones, which need the higher black.)
# A dark colour isn't black ink (2026-11-22, the user: AGB-AGSP-EUR-jill's dark green background clipped to black): dark
# colours have little Oklab chroma, so they pass as near-neutral ink, the histogram's peak is the colour and taking its
# colour off makes it black. Where the ink at that lightness has a hue (its median a,b at least INK_HUE from neutral;
# real black ink's noise averages out, median 0.014 on 273 prints, 17 % at INK_HUE or more), the black is neutral
# instead, at the ink's INK_BLACK quantile of lightness: the darkest go black, the colour gets darker but stays a colour.
# (Tried: an ink chroma limit of 0.02: much of the green is under it too, no change; no black point at all: washed out.)
PAPER_CHROMA = 0.04
PAPER_TOP = 0.1
PAPER_MIN = 0.03
PAPER_MIN_TOP = 0.01
PAPER_LIGHT = 0.6
PAPER_WHITE = 0.9
INK_MAX = 0.4
INK_MIN = 0.01
INK_BLACK = 0.1
INK_ABOVE_DARKEST = 0.1
INK_BINS = 40
INK_HUE = 0.025


def paper_white(bgr):
    """(the paper's colour BGR 0..1, the image with paper white and, where there's ink enough, ink black) or (None, None)."""
    lab = to_oklab(bgr)
    L = lab[..., 0]
    neutral = np.hypot(lab[..., 1], lab[..., 2]) < PAPER_CHROMA
    if neutral.mean() < PAPER_MIN:
        return None, None
    paper = neutral & (L >= np.quantile(L[neutral], 1 - PAPER_TOP))
    if paper.mean() < PAPER_MIN_TOP or np.median(L[paper]) < PAPER_LIGHT:
        return None, None
    lin = np.where(bgr <= 0.04045, bgr / 12.92, ((bgr + 0.055) / 1.055) ** 2.4)
    brightest = paper.copy()
    brightest[paper] = L[paper] >= np.quantile(L[paper], PAPER_WHITE)
    white_lin = np.median(lin[brightest], axis=0)  # the colour of the paper's brightest tenth, so its hue stays even
    ink = neutral & (L < INK_MAX)
    black_lin = np.zeros(3)
    if ink.mean() >= INK_MIN:
        black_lin = ink_black(L[ink], lin[ink], lab[..., 1][ink], lab[..., 2][ink])
    out = np.clip((lin - black_lin) / np.maximum(white_lin - black_lin, 1e-3), 0, 1)
    out = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.power(out, 1 / 2.4) - 0.055)
    return np.median(bgr[paper], axis=0), out.astype(np.float32)


def ink_black(L, lin, a, b):
    """The black point (linear BGR) of the ink's lightness L, colours lin and Oklab a, b (see above)."""
    edges = np.linspace(0, INK_MAX, INK_BINS + 1)
    h = np.convolve(np.histogram(L, edges)[0], np.ones(3) / 3, "same")
    peak = int(np.argmax(h))
    side = peak + next((i for i, v in enumerate(h[peak:]) if v < h[peak] / 2), len(h) - peak)
    level = min(edges[min(side, INK_BINS)], np.quantile(L, INK_BLACK) + INK_ABOVE_DARKEST)
    near = np.abs(L - level) < INK_MAX / INK_BINS / 2
    if near.any() and np.hypot(np.median(a[near]), np.median(b[near])) >= INK_HUE:  # a colour, not black ink
        return np.full(3, np.quantile(L, INK_BLACK) ** 3)
    return np.median(lin[near], axis=0) if near.any() else np.full(3, level ** 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--redo-frozen", action="store_true", help="frozen prints restored again, their images replaced (REDO_FROZEN=1)")
    args = ap.parse_args()
    gen = photos.generated(args.sample)
    prints_file, solve_file = os.path.join(gen, "prints", "prints.json"), os.path.join(gen, "solve", "solve.json")
    for p in (prints_file, solve_file):
        if not os.path.exists(p):
            sys.exit(f"{p} missing: run make prints first")
    result = json.load(open(prints_file))
    solved = json.load(open(solve_file))["label_photos"]
    out_dir = os.path.join(gen, "restore")
    os.makedirs(out_dir, exist_ok=True)
    base = lambda pid: os.path.join(out_dir, straighten.file_name(pid)[:-5])
    code = code_hash()
    jobs, wanted, keys = [], set(), {}
    frozen_ids = {p["id"] for p in result["prints"] if p.get("frozen")} if args.redo_frozen else set()
    for pid, job in print_jobs(gen, result, solved, args.redo_frozen).items():
        wanted |= {os.path.basename(base(pid)) + s for s in (".avif", ".json")}
        keys[pid] = inputs_key(job, code)
        if pid in frozen_ids or not os.path.exists(base(pid) + ".avif") or stored_key(base(pid) + ".json") != keys[pid]:
            jobs.append(job + (base(pid),))
    print(f"{len(keys) - len(jobs)} of {len(keys)} prints unchanged, {len(jobs)} to restore", flush=True)
    for f in os.listdir(out_dir):
        if f not in wanted and f != "index.html":
            os.remove(os.path.join(out_dir, f))
    import multiprocessing
    redone = {}
    with multiprocessing.Pool(args.workers) as pool:
        for n, (pid, desc) in enumerate(pool.imap_unordered(restore_print, jobs), 1):
            if desc is not None:
                steps.write_json(base(pid) + ".json", {**desc, "inputs": keys[pid]})
                if pid in frozen_ids:
                    redone[pid] = base(pid)
            if n % 20 == 0 or n == len(jobs):
                print(f"restored {n} of {len(jobs)} prints", flush=True)
    if args.redo_frozen:
        frozen.refreeze(redone)
        kept = sorted(frozen_ids - set(redone))
        print(f"REDO_FROZEN: {len(redone)} frozen images replaced; {len(kept)} kept theirs (too few label photos)"
              + (f": {' '.join(kept)}" if kept else ""), flush=True)
    page(out_dir, result, gen)
    print(f"page: {os.path.join(out_dir, 'index.html')}")


def code_hash():
    """A hash of the code a restored image depends on: this file, cuts.py and descreen.py."""
    h = hashlib.sha1()
    for f in (__file__, cuts.__file__, descreen.__file__):
        h.update(open(f, "rb").read())
    return h.hexdigest()


def inputs_key(job, code):
    """A hash of everything a print's restored image depends on (job_of's job, the code's hash): its shape, crop, whether
    joined, and per label photo used its key, pixels per mm, whether an approximate cut, and its straightened image's
    and cut's modification time and size (straighten rewrites them only when they change)."""
    pid, shape, own, px_per_mm, approximate, crop, joined = job
    stat = lambda f: [os.path.getmtime(f), os.path.getsize(f)] if os.path.exists(f) else None
    photos_used = [[k, round(float(px_per_mm.get(k, 0)), 4), k in approximate, stat(f), stat(straighten.cut_file(f))]
                   for k, f in sorted(own)]
    return hashlib.sha1(json.dumps([code, shape, crop, bool(joined), photos_used], sort_keys=True).encode()).hexdigest()


def stored_key(json_path):
    """The inputs key a restored image was made from (its .json's "inputs"), or None."""
    try:
        return json.load(open(json_path)).get("inputs")
    except (OSError, ValueError):
        return None


def print_jobs(gen, result, solved, redo_frozen=False):
    """print id -> restore_print's job but its output path: (id, shape, own [(key, image)], px per mm {key: ...},
    the approximate cuts {key}, crop, joined across families). Poor fits are left out; a print with fewer than MIN_PHOTOS others, or
    MIN_PRECISE that aren't approximate cuts, isn't restored at all (the user: fewer prints, all of them good, rather
    than bad ones among them)."""
    info = fit_info(gen, solved)
    _, poor, approximate, _, _ = info
    by_family = {}
    for p in result["prints"]:
        by_family.setdefault(p["family"], []).append(p)
    crops = {}
    for fam, ps in by_family.items():
        # the crop from the precise cuts where there are any
        keys = ([k for p in ps for k in p["keys"] if k not in poor and k not in approximate]
                or [k for p in ps for k in p["keys"] if k not in poor] or [k for p in ps for k in p["keys"]])
        found = [c for c in (straighten.load_cut(gen, k) for k in keys) if c is not None]
        # inside the cuts and cuts.INSET: for lack of reliable pixels out to the edge; ideally the canonical label
        crops[fam] = (cuts.crop(found, ps[0]["shape"], straighten.PX_PER_MM, straighten.MARGIN) if found
                      else canonical_crop(ps[0]["shape"]))
    frozen_tags = {}  # serial -> the tags of its frozen prints ("" for none)
    for p in result["prints"]:
        if p.get("frozen") and p.get("serial"):
            frozen_tags.setdefault(p["serial"], set()).add(p.get("tag") or "")
    jobs = {}
    for p in result["prints"]:
        if p.get("frozen") and not redo_frozen:  # its image is the frozen one (src/frozen.py); again by REDO_FROZEN=1
            continue
        if p.get("several_serials"):  # its label photos read several serials: to be fixed by hand first (stored-prints.md)
            continue
        tags = frozen_tags.get(p.get("serial"))
        if tags and not p.get("frozen") and (not p.get("tag") or p["tag"] in tags):  # a frozen print of its serial and tag is done (the user,
            continue                                          # 2026-11-23); an untagged print is any print of its serial
        job = job_of(p, info, crops[p["family"]])
        if job:
            jobs[p["id"]] = job
    return jobs


def fit_info(gen, solved):
    """(px per mm {key: the photo's pixels per mm at the label, from the fit}, poor fits {key}, approximate cuts {key},
    key -> its straightened image, the shape each was fitted as {key: shape})."""
    import solve as solve_step
    px_per_mm = {}
    for k, r in solved.items():
        lw, lh = shapes.LABEL_MM[r["shape"]]
        px_per_mm[k] = solve_step.local_scale(np.array(r["cut_to_photo"]), [0, 0, lw, lh])
    poor = {k for k, r in solved.items() if solve_step.poor_fit(r)}
    approximate = {k for k, r in solved.items() if solve_step.approximate_cut(r)}
    return (px_per_mm, poor, approximate, lambda k: os.path.join(gen, "straighten", straighten.file_name(k)),
            {k: r["shape"] for k, r in solved.items()})


def job_of(p, info, crop):
    """A print's job for restore_print but its output path, or None if it has too few label photos to restore."""
    px_per_mm, poor, approximate, image, shape_of = info
    # a label photo fitted as another shape than the print's (joined by hand: a CGB label fitted as DMG, 2026-11-14)
    # is straightened to another size and can't be combined: left out, like a poor fit
    other = [k for k in p["keys"] if shape_of.get(k) != p["shape"]]
    if other:
        print(f"{p['id']}: left out, fitted as another shape than the print's {p['shape']}: "
              + ", ".join(f"{k} ({shape_of.get(k)})" for k in other), flush=True)
    own = [(k, image(k)) for k in p["keys"] if k not in poor and k not in other]
    if len(own) < MIN_PHOTOS or sum(k not in approximate for k, _ in own) < MIN_PRECISE:
        return None
    return (p["id"], p["shape"], own, px_per_mm, approximate & {k for k, _ in own}, crop, len(p.get("families", [])) > 1)


def page(out_dir, result, gen):
    """index.html: per print, the restored image (paper white where found, else median colours), and its label photos
    straightened (the same crop)."""
    P, M = straighten.PX_PER_MM, straighten.MARGIN
    rel = os.path.relpath(os.path.join(gen, "straighten"), out_dir)
    figs = []
    for p in sorted(result["prints"], key=lambda p: -len(p["keys"])):
        b = straighten.file_name(p["id"])[:-5]
        if not os.path.exists(os.path.join(out_dir, b + ".avif")):
            continue
        desc = json.load(open(os.path.join(out_dir, b + ".json"))) if os.path.exists(os.path.join(out_dir, b + ".json")) else {}
        c = desc.get("crop") or canonical_crop(p["shape"])
        (cw, ch), _ = straighten.canvas(p["shape"])
        # a straightened label photo cropped by CSS: the image scaled so the crop is 160 px wide
        scale = 160 / c["w"]
        crop = lambda k: (f'<div class="src" style="width:{c["w"] * scale:.0f}px;height:{c["h"] * scale:.0f}px">'
                          f'<img loading="lazy" src="{rel}/{straighten.file_name(k)}" style="width:{cw * scale:.0f}px;'
                          f'margin:{-c["y"] * scale:.0f}px 0 0 {-c["x"] * scale:.0f}px"></div>')
        sources = "".join(crop(k) for k in desc.get("keys", [])[:steps.PAGE_SOURCES]) + steps.more(len(desc.get("keys", [])))
        figs.append(f'<figure><div class="pair"><img loading="lazy" src="{b}.avif"></div>'
                    f'<figcaption><b>{html.escape(str(p["serial"] or p["release"] or "?"))}</b>: {len(desc.get("keys", []))} label photos ({len(desc.get("approximate", []))} approximate cuts)'
                    f'{"" if desc.get("paper") else "; no paper found: median colours"}; label photos per band, finest first: {desc.get("bands")}</figcaption>'
                    f'<div class="sources">{sources}</div></figure>')
    with open(os.path.join(out_dir, "index.html"), "w") as f:
        f.write(f"""<!doctype html><meta charset="utf-8"><title>restore</title>
<style>body{{font:14px system-ui;margin:16px;background:#333;color:#eee}} figure{{display:block;margin:12px 0 24px}} .pair img{{width:340px;margin-right:6px}}
figcaption{{font-size:12px;margin:4px 0}} .src{{display:inline-block;overflow:hidden;margin:2px}} .src img{{display:block}}</style>
<h1>restore</h1>
<p>{steps.shown(len(figs))} restored prints, the most label photos first. The restored print: the median of its label photos per band, their colours evened to their median, then its paper made white (clipping a little) where paper is found. Below: its label photos straightened, the same crop.</p>
{"".join(steps.few(figs))}""")


if __name__ == "__main__":
    main()
