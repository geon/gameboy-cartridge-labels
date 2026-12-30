# wanted: the cartridges that need photos, for people helping to find them (written by publish: wanted.html, wanted.json).
# Each game should have at least TARGET good label photos per region group (the user, 2026-12-01; until then: only the
#   prints closest to being restored, at most 2 photos short of restore's MIN_PHOTOS, 2026-11-16). Fuzzy on
#   purpose: each usable label photo (not a poor fit) counts its credit, 0..1, from optimize.py's badness against its
#   print's image (restore's, or the frozen one): GOOD_BADNESS or less counts 1, falling linearly to 0 at
#   ZERO_BADNESS. So 3 good photos make TARGET, or 2 good and 3 medium (badness 0.8: 0.4 each), or about 8 medium.
#   Calibrated on the frozen prints (2026-12-01): the photos they were restored from had badness 0.30/0.54/0.92 at
#   10/50/90 %; their best, 2nd and 3rd photos 0.41, 0.50, 0.59 at the median; 64 % of them reach TARGET.
#   A print with no image has nothing to measure against: each of its usable label photos counts UNMEASURED_CREDIT
#   (the credit of the frozen prints' median photo).
#   Measured in publish (optimize.measure_all per print with an image, cached with review-prints' in
#   <generated>/measures/).
# A group is a game (the database's game id), a title and a region group: Japan, USA, Europe (the user, 2026-12-01: the
#   art often differs; USA and Europe were one group from 2026-11-16), any other region its own (REGION_GROUP). By title
#   too (title_key; the user, 2026-12-30): Pro Foot was hidden by Three Lions and Golden Goal, one game in Europe. A group
#   whose best print reaches TARGET, or that has a frozen print, is covered; else each of its prints is wanted (the
#   user, 2026-12-11: a frozen print is good enough, whatever its credit; foil labels, CGB-BYTE-USA-amy, score low
#   against any image; frozen prints were wanted from 2026-12-01 to be refrozen). A group of Japan, USA or Europe with no print at all is wanted as one entry
#   with no print (print null), its releases' serials; releases of other or unknown regions (Chinese, Korean,
#   Brazilian, those with no serial in the database) aren't, for now.
#   Prints with no release (no title) aren't listed.
#   Nor are special cartridges, whose shells the pipeline can't fit (the user, 2026-11-30; special()): rumble, tilt
#   sensor, infrared (the database's cartridgeFeatures), and by the game code's first letter, as the database misses
#   some (AGB: V rumble, U solar sensor, K tilt, R gyro; DMG/CGB: K tilt, H infrared). A real-time clock, GBA features
#   or the sewing-machine link don't change the shell: those are wanted.
#   Nor, for now, unlicensed or pirate releases (the database's licensing; the user, 2026-11-30: to be handled later).
#   Nor the releases in NOT_WANTED (not-wanted.json: release id -> title and why): shop displays, trial versions,
#   giveaway and service cartridges, some possibly never released, and cartridges that aren't games (e-Readers, music
#   players, a DS game's expansion) (the user, 2026-12-30).
# Ranked by what gives new images soonest (the user, 2026-12-30: quality is good now, coverage first; until then only by
#   credit short, the games with an image first): the groups one photo short of an image (photos_to_image: needed(), of
#   their best print), then two, then three (no usable photo), then those with an image; in each of the first three, the
#   games with no image in any region or title first (game_has_image). search_log.priority, also the searches' order.
#   Then by credit short of TARGET (least first), then whether the label photos
#   agree (all read the same serial, and no tile differs between any two: prints.py's pair comparison), then the
#   lowest resolution among them (photo px per mm at the label).
# wanted.json per entry: print (null for a group with none), release, game, title, system, tag (the user's, or null),
# region, serials (the print's own as read; else the release's in its region group), credit, short, needed (good
# photos still needed, about), the photos it has (their sources), the numbers ranked by, and search links: Google Lens
# by its label photo, only for the best print of each row of wanted.html (add_lens, published in LENS_DIR; the
# user, 2026-12-01: Lens does better than the eBay search by title and Google Images by serial, removed); none for the
# others; for a group with no print (no photo to search by), Google Images by each serial (kept: the user, 2026-12-01)
# and by "gameboy cartridge <title>" (the user, 2026-12-30).
# wanted.html: plain, for the people helping: a section per system (Game Boy, Color, Advance), linked from the top
# with its count, and the total, listed as on index.html (the user, 2026-11-17, 2026-11-18); in each, one row per game, title and region group (the user, 2026-11-17: a game's prints of
# one region group were rows that looked alike), at its best print's rank: the label photo Google Lens searches by (above
# the title, half its width; the user, 2026-12-01), title, serials, search links (games()).
import functools, html, json, math, multiprocessing, os, re, sys, unicodedata
import urllib.parse
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import solve, shapes, serials as serials_module
import ebay_photos, optimize, search_log, straighten

MIN_PHOTOS, MIN_PRECISE = 3, 1  # as restore's (not imported: restore loads much more)
TARGET = 3.0
GOOD_BADNESS, ZERO_BADNESS = 0.5, 1.0
UNMEASURED_CREDIT = 0.9
REGION_GROUP = {**ebay_photos.REGION_GROUP, "SCN": "EUR"}  # Scandinavia (the user, 2026-11-16)
MAIN_REGIONS = ("JPN", "USA", "EUR")
NOT_WANTED = "not-wanted.json"
SYSTEMS = {"dmg": "Game Boy", "cgb": "Game Boy Color", "agb": "Game Boy Advance"}


def px_per_mm(r):
    """A label photo's photo pixels per mm at the label (its solve record)."""
    lw, lh = shapes.LABEL_MM[r["shape"]]
    return float(solve.local_scale(np.array(r["cut_to_photo"]), [0, 0, lw, lh]))


def needed(keys, solved):
    """How many more label photos a print needs to be restored (review-prints' ranking, rank())."""
    used = [k for k in keys if not solve.poor_fit(solved[k])]
    precise = [k for k in used if not solve.approximate_cut(solved[k])]
    return max(MIN_PHOTOS - len(used), MIN_PRECISE - len(precise), 0)


def credit(badness):
    """A measured label photo's credit, 0..1 (see the head of this file)."""
    return float(np.clip((ZERO_BADNESS - badness) / (ZERO_BADNESS - GOOD_BADNESS), 0, 1))


def print_credit(keys, solved, measured):
    """A print's credit: the sum of its usable label photos' (poor fits and unfitted ones count 0). measured: {key:
    optimize.measure's measures or None} for a print with an image, None for one without."""
    usable = [k for k in keys if k in solved and not solve.poor_fit(solved[k])]
    if measured is None:
        return UNMEASURED_CREDIT * len(usable)
    return sum(credit(optimize.badness(measured.get(k))) for k in usable)


def region_group(serial, release):
    """A print's region group: its serial's region, else its release's (ebay_photos.region_of)."""
    region = serials_module.region_of(serial)
    if region:
        return REGION_GROUP.get(region, region)
    if release:
        return ebay_photos.region_of(release)[1]
    return None


SPECIAL_FEATURES = {"rumble", "tiltSensor", "infrared"}
SPECIAL_CODE_LETTERS = {"agb": "VUKR", "cgb": "KH", "dmg": "KH"}


def special(release):
    """Whether a release is a special cartridge (see the head of this file)."""
    code = release["id"].split("-")[-1]
    return bool(SPECIAL_FEATURES & set(release.get("cartridgeFeatures") or [])) or \
        (len(code) == 4 and code[0] in SPECIAL_CODE_LETTERS.get(release["system"], ""))


@functools.cache
def not_wanted():
    """The ids of the releases left out by hand (NOT_WANTED)."""
    return set(json.load(open(NOT_WANTED)))


def official_standard(release):
    return not special(release) and release.get("licensing") not in ("unlicensed", "pirate") and \
        release["id"] not in not_wanted()


def title_key(title):
    """A title for comparing: its letters and digits (any script), without case, accents, spaces or punctuation, a
    trailing article first ("Legend of Zelda, The - ..." as "The Legend of Zelda: ...")."""
    t = "".join(c for c in unicodedata.normalize("NFKD", ebay_photos.query_title(title)) if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", "", t.casefold())


def group_key(release, group):
    """What the wanted list counts photos per: the game, its title and the region group."""
    return release.get("gameId") or release["id"], title_key(release["title"]), group


def row_key(e):
    """A wanted entry's row in wanted.html: its group (group_key), and the system."""
    return e["system"], e["game"], title_key(e["title"]), e["region"]


def entries(prints, images, solved, serials, releases, sources, pair_differences, measured):
    """The wanted entries, best first. prints: prints.json's; images: print ids with an image (restore's or frozen);
    serials: read-serials' serials.json; releases: database id -> record; sources: SHA-1 -> {source, page_url,
    image_url}; pair_differences: (key, key) -> differing tiles (either order); measured: optimize.measure_all's."""
    groups = {}  # group_key -> [(print, release, region, credit)]
    for p in prints:
        r = releases.get(p["release"])
        if not r or not p["keys"] or not official_standard(r):
            continue
        group = region_group(p["serial"], r)
        c = print_credit(p["keys"], solved, {k: measured.get(k) for k in p["keys"]} if p["id"] in images else None)
        groups.setdefault(group_key(r, group), []).append((p, r, group, c))
    with_image = {r.get("gameId") or r["id"] for p in prints if p["id"] in images and (r := releases.get(p["release"]))}
    out = []
    for members in groups.values():
        if max(c for *_, c in members) >= TARGET or any(p.get("frozen") for p, *_ in members):
            continue
        to_image = 0 if any(p["id"] in images for p, *_ in members) else \
            max(1, min(needed([k for k in p["keys"] if k in solved], solved) for p, *_ in members))
        for p, r, group, c in members:
            agree = agreeing(p["keys"], {k: (serials.get(k) or {}).get("serial") for k in p["keys"]}, pair_differences)
            if p["serial"]:
                serial_list = [p["serial"]]
            else:
                serial_list = [s for s in serials_module.cartridge_serials(r) if region_group(s, None) in (group, None)] or [r["id"]]
            res = [px_per_mm(solved[k]) for k in p["keys"] if k in solved]
            out.append(entry(p["id"], r, group, serial_list, c, p.get("tag"), agree,
                             round(min(res), 1) if res else None, [sources.get(k.split("@")[0], {}) for k in p["keys"]],
                             to_image, (r.get("gameId") or r["id"]) in with_image))
    # the groups of Japan, USA and Europe with no print
    missing = {}
    for r in releases.values():
        if not r.get("title") or not official_standard(r):
            continue
        group = ebay_photos.region_of(r)[1]
        if group in MAIN_REGIONS and group_key(r, group) not in groups:
            missing.setdefault(group_key(r, group), []).append(r)
    for (*_, group), rs in missing.items():
        rs.sort(key=lambda r: r["id"])
        serial_list = []
        for r in rs:
            for s in serials_module.cartridge_serials(r) or [r["id"]]:
                if region_group(s, None) in (group, None) and s not in serial_list:
                    serial_list.append(s)
        out.append(entry(None, rs[0], group, serial_list or [r["id"] for r in rs], 0.0, None, None, None, [],
                         MIN_PHOTOS, (rs[0].get("gameId") or rs[0]["id"]) in with_image))
    out.sort(key=lambda e: (search_log.priority(e), e["short"], e["agree"] is not True, -(e["px_per_mm"] or 0), e["title"].casefold()))
    return out


def entry(pid, r, group, serial_list, c, tag, agree, res, srcs, to_image, game_has_image):
    short = round(max(TARGET - c, 0), 2)
    images = lambda label, q: {"label": f"Google Images: {label}", "url": "https://www.google.com/search?" +
                               urllib.parse.urlencode({"tbm": "isch", "q": q})}
    title = ebay_photos.query_title(r["title"])
    return {"print": pid, "release": r["id"], "game": r.get("gameId") or r["id"], "title": r["title"],
            "system": r["system"], "tag": tag, "region": group, "serials": serial_list, "credit": round(c, 2),
            "short": short, "needed": max(1, math.ceil(short - 1e-9)),
            "photos_to_image": to_image, "game_has_image": game_has_image, "photos": len(srcs), "agree": agree, "px_per_mm": res,
            "sources": srcs,
            "search": [] if pid else [images(s, f'"{s}"') for s in serial_list] + [images(title, f"gameboy cartridge {title}")]}


def agreeing(keys, reads, pair_differences):
    """Whether label photos agree: all read the same serial (reads: key -> serial or None), and no tile differs between
    any two. None for fewer than two."""
    if len(keys) < 2:
        return None
    tiles = [pair_differences.get((a, b)) for i, a in enumerate(keys) for b in keys[i + 1:]]
    return len(set(reads[k] for k in keys)) == 1 and None not in reads.values() and all(t == 0 for t in tiles)


def rank(keys, solved, reads, pair_differences):
    """The wanted list's ranking of label photos as one print (lower is better): photos needed, whether they agree,
    then the lowest resolution among them. Also used by review-prints for its same-serial groups."""
    return (needed(keys, solved), agreeing(keys, reads, pair_differences) is not True,
            -min(px_per_mm(solved[k]) for k in keys))


SITE = "https://geon.github.io/gameboy-cartridge-labels/"  # where make publish puts generated/publish (gh-pages)
LENS_DIR = "label-photos"
LENS_WIDTH, LENS_QUALITY = 300, 80  # low resolution is enough for a reverse image search (the user, 2026-12-01)
# Lens finds more with the whole cartridge in the image than the label alone (the user, 2026-12-16): the label is
# pasted on a photo of an empty cartridge of its shell's colour, the gameboy-cartridge-catalog's templates, placed as
# that catalog places its labels (CATALOG_GEOMETRY, its CartridgeComponent.module.css, in mm: cartridge width and
# height, label width and height, the label's top). The shell's colour as the catalog picks it: shell-colors.tsv's
# for the release (or the start of a serial; the print's tag in brackets), else black for Game Boy Color enhanced
# Game Boy releases, gray for the others, clear for Color, gray for Advance; a colour with no template gets that default.
CATALOG = "../gameboy-cartridge-catalog"
TEMPLATES = os.path.join(CATALOG, "public", "cartridge-templates")
SHELL_COLORS = os.path.join(CATALOG, "shell-colors.tsv")
CATALOG_GEOMETRY = {"dmg": (57, 65, 42.5, 37, 19.1), "cgb": (57, 65, 41.5, 37, 22.25), "agb": (60, 34.5, 43, 22, 8.2)}
LABEL_RADIUS_MM = 1.4                 # the catalog's label corners
SHADOW_MM, SHADOW_BLUR_MM, SHADOW_ALPHA = 0.2, 0.1, 0.2   # the catalog's label shadow: down, blur, opacity
TEMPLATE_FILE = {("cgb", "clear"): "cgb.png", ("cgb", "clear-pink"): "cgb-tilt-pink.png"}  # else <shape>-<colour>.png


def lens_key(keys, solved, gen):
    """The label photo to search by: of the print's usable label photos with a straightened image, the one the edge
    models are surest of (as src/lens_photos.py picks), or None."""
    keys = [k for k in keys if k in solved and not solve.poor_fit(solved[k])
            and os.path.exists(os.path.join(gen, "straighten", straighten.file_name(k)))]
    return max(keys, key=lambda k: ((solved[k].get("edge") or {}).get("label_confidence") or 0, k), default=None)


def lens_size(shape):
    """A Lens image's width and height in px: the whole cartridge (CATALOG_GEOMETRY), its label (shapes.LABEL_MM)
    LENS_WIDTH px wide."""
    cw, ch = CATALOG_GEOMETRY[shape][:2]
    s = LENS_WIDTH / shapes.LABEL_MM[shape][0]
    return [round(cw * s), round(ch * s)]


def shell_colors():
    """shell-colors.tsv: [(release id or start of a serial, tag or None, colour)]."""
    out = []
    for line in open(SHELL_COLORS, encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if line.startswith("#") or len(f) < 2 or f[0] == "release":
            continue
        m = re.fullmatch(r"(.*?)(?:\[(.*)\])?", f[0])
        out.append((m.group(1), m.group(2), f[1]))
    return out


def shell_color(e, shape, releases, colors):
    """A wanted entry's shell colour (see CATALOG): colors (shell_colors()) the longest entry naming its release or
    starting one of its serials, with its tag; else the default for its shape and release."""
    hits = [(len(k), c) for k, tag, c in colors if tag == e.get("tag")
            and (k == e["release"] or any(s.startswith(k) for s in e["serials"]))]
    if hits:
        return max(hits)[1]
    if shape == "dmg":
        return "black" if (releases.get(e["release"]) or {}).get("gameBoyColorEnhanced") else "gray"
    return "clear" if shape == "cgb" else "gray"


def template_file(shape, color):
    """The template image for a shape and shell colour, the shape's default colour's if it has none."""
    f = os.path.join(TEMPLATES, TEMPLATE_FILE.get((shape, color), f"{shape}-{color}.png"))
    if os.path.exists(f):
        return f
    return os.path.join(TEMPLATES, TEMPLATE_FILE.get((shape, "clear"), f"{shape}-gray.png"))


def lens_image(job):
    """Writes one label photo's straightened image cropped to the label (shapes.LABEL_MM, nothing more: the user,
    2026-12-01), with rounded corners and a shadow, on its cartridge template (centred on the catalog's label), over
    white, as a small JPEG of lens_size: job (source, destination, shape, template). False if unreadable."""
    import cv2
    src, dst, shape, template = job
    img = cv2.imread(src)
    tpl = cv2.imread(template, cv2.IMREAD_UNCHANGED)
    if img is None or tpl is None:
        return False
    lw, lh = shapes.LABEL_MM[shape]
    m = round(straighten.MARGIN * straighten.PX_PER_MM)
    img = img[m:m + round(lh * straighten.PX_PER_MM), m:m + round(lw * straighten.PX_PER_MM)]
    W, H = lens_size(shape)
    s = LENS_WIDTH / lw                                   # px per mm
    tpl = cv2.resize(tpl, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    a = tpl[:, :, 3:] if tpl.shape[2] == 4 else np.ones((H, W, 1), np.float32)
    out = tpl[:, :, :3] * a + (1 - a)                     # over white
    cw, ch, _, clh, top = CATALOG_GEOMETRY[shape]
    x0, y0 = (cw - lw) / 2 * s, (top + (clh - lh) / 2) * s
    # The label's shape (a rounded rectangle) drawn 4 times larger and shrunk, for smooth edges.
    k = 4
    mask = np.zeros((H * k, W * k), np.uint8)
    r = LABEL_RADIUS_MM * s * k
    x1, y1, x2, y2 = x0 * k, y0 * k, (x0 + lw * s) * k, (y0 + lh * s) * k
    cv2.rectangle(mask, (round(x1 + r), round(y1)), (round(x2 - r), round(y2)), 255, -1)
    cv2.rectangle(mask, (round(x1), round(y1 + r)), (round(x2), round(y2 - r)), 255, -1)
    for cx, cy in ((x1 + r, y1 + r), (x2 - r, y1 + r), (x2 - r, y2 - r), (x1 + r, y2 - r)):
        cv2.circle(mask, (round(cx), round(cy)), round(r), 255, -1)
    mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32)[:, :, None] / 255
    shadow = np.roll(mask, round(SHADOW_MM * s), axis=0)
    shadow = cv2.GaussianBlur(shadow, (0, 0), max(SHADOW_BLUR_MM * s, 0.5))[:, :, None] * SHADOW_ALPHA
    out *= 1 - shadow
    label = np.ones_like(out)
    X, Y = round(x0), round(y0)
    label[Y:Y + round(lh * s), X:X + LENS_WIDTH] = cv2.resize(img, (LENS_WIDTH, round(lh * s)), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    out = out * (1 - mask) + label * mask
    return cv2.imwrite(dst, np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, LENS_QUALITY])


def add_lens(out_dir, wanted, keys_of, solved, gen, workers, releases):
    """For each row of wanted.html (games()), its best print's label photo published (<out_dir>/LENS_DIR/<print>.jpg:
    lens_key's, straightened, cropped to the label, LENS_WIDTH px wide, on its cartridge: lens_image) and a Google Lens
    search by it as that print's search link (the user, 2026-12-01: the only label photos published, see publish.py;
    one per row, not every wanted print's). wanted: best first. keys_of: print id -> its label photos. releases: the
    database's, by id. Returns how many written."""
    os.makedirs(os.path.join(out_dir, LENS_DIR), exist_ok=True)
    colors = shell_colors()
    jobs, found, rows = [], {}, set()
    for e in wanted:
        if row_key(e) in rows:
            continue
        rows.add(row_key(e))
        k = e["print"] and lens_key(keys_of.get(e["print"], []), solved, gen)
        if k:
            name = f"{LENS_DIR}/{e['print']}.jpg"
            shape = solved[k]["shape"]
            jobs.append((os.path.join(gen, "straighten", straighten.file_name(k)), os.path.join(out_dir, name), shape,
                         template_file(shape, shell_color(e, shape, releases, colors))))
            found[e["print"]] = name, lens_size(shape)
    with multiprocessing.Pool(workers) as pool:
        ok = dict(zip((j[1] for j in jobs), pool.map(lens_image, jobs, chunksize=16)))
    for e in wanted:
        name, size = found.get(e["print"], (None, None))
        if name and ok.get(os.path.join(out_dir, name)):
            url = "https://lens.google.com/uploadbyurl?" + urllib.parse.urlencode({"url": SITE + urllib.parse.quote(name)})
            e["search"].append({"label": "Google Lens", "url": url})
            e["lens_image"], e["lens_size"] = name, size
    return sum(ok.values())


def games(wanted):
    """The wanted entries as rows, one per game, title and region group, at its best print's place: title (the best print's),
    system, region, serials (all its prints', best first), search links, prints, lens_image and lens_size (its best print's, or None)."""
    rows = {}
    for e in wanted:
        row = rows.setdefault(row_key(e),
                              {"title": e["title"], "system": e["system"], "region": e["region"], "serials": [],
                               "search": [], "prints": [], "lens_image": None, "lens_size": None})
        if not row["lens_image"] and e.get("lens_image"):
            row["lens_image"], row["lens_size"] = e["lens_image"], e["lens_size"]
        row["prints"].append(e)
        for s in e["serials"]:
            if s not in row["serials"]:
                row["serials"].append(s)
        for l in e["search"]:
            if l not in row["search"]:
                row["search"].append(l)
    return list(rows.values())


def page(out_dir, wanted):
    """wanted.html: the wanted prints, best first, kept plain for the people helping (the user, 2026-11-16: no talk of
    agreement or of the photos already there)."""
    toc, sections = [], []
    for system, name in SYSTEMS.items():
        rows = []
        for e in games(wanted):
            if e["system"] != system:
                continue
            links = " · ".join(f'<a href="{html.escape(l["url"])}">{html.escape(l["label"])}</a>' for l in e["search"])
            img = (f'<img src="{html.escape(urllib.parse.quote(e["lens_image"]))}" width="{e["lens_size"][0]}" height="{e["lens_size"][1]}" '
                   f'style="width:{e["lens_size"][0] // 2}px;height:auto" loading="lazy" alt=""><br>'
                   if e["lens_image"] else "")
            rows.append(f'<tr><td>{img}<b>{html.escape(e["title"])}</b></td>'
                        f'<td>{"<br>".join(html.escape(s) for s in e["serials"])}</td><td>{links}</td></tr>')
        if rows:
            toc.append((f'<li><a href="#{system}">{name}</a>: {len(rows)} cartridges</li>', len(rows)))
            sections.append(f'<h2 id="{system}">{name}</h2>\n<table><tr><th>Game</th><th>Serial</th><th>Search</th></tr>{"".join(rows)}</table>')
    with open(os.path.join(out_dir, "wanted.html"), "w") as f:
        f.write(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Wanted photos</title>
<style>body{{font:14px system-ui;margin:16px;background:#333;color:#eee}} a{{color:#9cf}} .dim{{color:#bbb;font-size:12px}}
table{{border-collapse:collapse}} td,th{{padding:4px 8px;border-bottom:1px solid #555;text-align:left;vertical-align:top}}</style>
<p><a href="index.html">All labels</a></p>
<h1>Wanted photos</h1>
<p>Photos of these cartridges help the most, top of the list first. Sharp photos showing the whole label are best.</p>
<p>If you take or find some photos, please upload them here: <a href="https://www.dropbox.com/request/9pv35ozb0iieahq3z3uf">https://www.dropbox.com/request/9pv35ozb0iieahq3z3uf</a>
<ul>{"".join(t for t, _ in toc)}<li>Total: {sum(n for _, n in toc)} cartridges</li></ul>
{chr(10).join(sections)}""")
