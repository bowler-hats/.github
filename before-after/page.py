"""Reads the captures of compare.mjs, compares by picture what the reading found alike, and writes page.html
(self-contained: whole pages before and after, changes framed, linked scrolling) and summary.txt.

    python3 -I page.py <output folder>

Exit code: 0 everything compared, 3 something could not be compared or needs a look.
"""
import base64
import html
import io
import json
import pathlib
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from PIL import Image, ImageChops

Image.MAX_IMAGE_PIXELS = None
NAMES = {"desktop": "ordinateur", "phone": "téléphone", "dark": "ordinateur, thème sombre"}
DIFFERENT = 36  # out of 255: the smoothing of text that moved by a fraction of a pixel reaches 30
NEAR = 12  # two changes closer than this, in pixels of the page, make one frame (twice as much from top to bottom: lines of a list)
MAX_WEBP = 16383  # the format holds no wider picture
SHARP_HEIGHT = 30000  # a higher page is shown at single definition, and at half of it away from its changes (it is compared at full definition)


class Page:
    """A whole page in tiles, loaded on demand: a page of 200 screens does not fit in one picture."""

    def __init__(self, files):
        self.files = files
        sizes = [Image.open(f).size for f in files]
        self.width = sizes[0][0]
        self.heights = [s[1] for s in sizes]
        self.height = sum(self.heights)
        self.loaded = {}

    def tile(self, i):
        if i not in self.loaded:
            if len(self.loaded) > 2:
                self.loaded.pop(next(iter(self.loaded)))
            self.loaded[i] = Image.open(self.files[i]).convert("RGB")
        return self.loaded[i]

    def rows(self, top, bottom):
        """The lines top to bottom, as one picture."""
        out = Image.new("RGB", (self.width, bottom - top))
        y = 0
        for i, height in enumerate(self.heights):
            if y < bottom and y + height > top:
                out.paste(self.tile(i), (0, y - top))
            y += height
        return out


def merged(boxes, width, height):
    """Boxes [x, y, w, h] that touch become the one that holds them; what falls outside the picture is left out."""
    out = []
    corners = [(max(0, x), max(0, y), min(width, x + w), min(height, y + h)) for x, y, w, h in boxes]
    for box in sorted((c for c in corners if c[2] > c[0] and c[3] > c[1]), key=lambda c: (c[0] - c[2]) * (c[3] - c[1])):
        while near := next((o for o in out if o[0] <= box[2] + NEAR and box[0] <= o[2] + NEAR and o[1] <= box[3] + 2 * NEAR and box[1] <= o[3] + 2 * NEAR), None):
            out.remove(near)
            box = (min(box[0], near[0]), min(box[1], near[1]), max(box[2], near[2]), max(box[3], near[3]))
        out.append(box)
    return out


def framed(side):
    """The frames of one picture, [left, top, right, bottom, dashed]: a dashed one inside a full one says nothing more."""
    full = merged(side["full"], side["width"], side["seen"])
    dashed = [d for d in merged(side["dashed"], side["width"], side["seen"])
              if not any(f[0] - NEAR <= d[0] and f[1] - NEAR <= d[1] and f[2] + NEAR >= d[2] and f[3] + NEAR >= d[3] for f in full)]
    return [[*f, 0] for f in full] + [[*d, 1] for d in dashed]


def looks_different(a, b, leaf, scale):
    """Whether the same element has another picture on each side, whatever the reading of the page said: means of 8 x 8
    pixels, at the best of the nine shifts of one pixel, since text drawn at another height is smoothed otherwise."""
    w, h = round(leaf[4]), round(leaf[5])
    if min(w, h) < 2 or w * h > 4_000_000:
        return False

    def means(page, x, y):
        x, y = round(x * scale), round(y * scale)
        if x < 0 or y < 0 or x + w * scale > page.width or y + h * scale > page.height:
            return None
        crop = page.rows(y, y + h * scale).crop((x, 0, x + w * scale, h * scale))
        return crop.resize((max(1, round(w / 8)), max(1, round(h / 8))), Image.BOX)

    after = means(b, leaf[2], leaf[3])
    if after is None:
        return False
    best = 255
    for dy, dx in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
        if (before := means(a, leaf[0] + dx, leaf[1] + dy)) is not None:
            best = min(best, max(high for _, high in ImageChops.difference(before, after).getextrema()))
        if best <= DIFFERENT:
            return False
    return True


def across(y, links, back=False):
    """The height, on the other page, of what stands at height y on this one."""
    points = [(q, p) if back else (p, q) for p, q in links]
    for (a, b), (c, d) in zip(points, points[1:]):
        if y <= c:
            return b if c == a else b + (y - a) * (d - b) / (c - a)
    return points[-1][1]


def pictures(side, changes):
    """The tiles of one page, ready for page.html; `changes` are the heights, from and to, where something differs."""
    page = Page(side["files"])
    scale = page.width / side["width"]
    sharp = page.height / scale <= SHARP_HEIGHT
    out = []
    top = 0
    for i, height in enumerate(page.heights):
        im = page.tile(i)
        near = any(y < top + height / scale and z >= top for y, z in changes)
        top += height / scale
        smaller = scale if near else 2 * scale
        if not sharp and smaller > 1:
            im = im.resize((round(im.width / smaller), round(im.height / smaller)))
        data = io.BytesIO()
        if im.width > MAX_WEBP:
            im = im.resize((MAX_WEBP, im.height))
        im.save(data, "WEBP", quality=80 if sharp else 55, method=2)
        out.append(["data:image/webp;base64," + base64.b64encode(data.getvalue()).decode(), height / scale])
    return out


def view(title, capture, before, after, note=""):
    """What page.html needs to show one screen: both pictures, their frames, the stops of the arrows, the links between both."""
    a, b = (framed(side) if side else [] for side in (before, after))
    heights = [before["seen"] if before else 0, after["seen"]]
    links = [[0, 0], *(p for p in capture.get("links", []) if before and p[0] < heights[0] and p[1] < heights[1]), heights]
    stops = []
    for y, z in sorted([(across(f[1], links, True), f[1]) for f in b] + [(f[1], across(f[1], links)) for f in a], key=lambda s: s[1]):
        if not stops or z - stops[-1][1] > 40:
            stops.append([y, z])
    stops = stops or [[0, 0]]
    for i, frames in enumerate((a, b)):
        for f in frames:
            f.append(min(range(len(stops)), key=lambda n: abs(stops[n][i] - f[1])))
    places = [[[s[i], s[i]] for s in stops] + [[f[1], f[3]] for f in frames] for i, frames in enumerate((a, b))]
    return dict(t=title, p=capture["profile"], w=max(before["width"] if before else 0, after["width"]), wa=before["width"] if before else 0, wb=after["width"],
                ha=heights[0], hb=heights[1], n=note, fa=a, fb=b, z=stops, l=links, A=pictures(before, places[0]) if before else [], B=pictures(after, places[1]))


def compare(capture):
    try:
        return compared(capture)
    except Exception as e:  # one screen that fails does not lose the others
        return (f"{capture['name']} · {NAMES[capture['profile']]}", f"NON COMPARÉ : {type(e).__name__} {str(e)[:200]}", "ko"), [], True


def compared(capture):
    """One screen in one profile: its line (name, verdict, class), its views when it changes, whether it needs a look."""
    title = f"{capture['name']} · {NAMES[capture['profile']]}"
    before, after = capture.get("before"), capture.get("after")
    alerts = ["erreur de script dans la page : " + " ; ".join(capture["errors"])] if capture["errors"] else []
    tall = max((s for s in (before, after) if s), key=lambda s: s["height"], default=None)
    if tall and tall["height"] > tall["seen"]:
        alerts.append(f"très long : images sur {tall['seen']} px de {tall['height']}")
    if capture.get("failed"):
        return (title, " ; ".join(["NON COMPARÉ : " + capture["failed"], *alerts]), "ko"), [], True
    if not before:
        # Nothing to compare with: the new screen is shown whole. An address the base does not serve is a new page; any
        # other failure of the base (a step that finds no button) may also hide a comparison, so it asks for a look.
        alerts = [capture["fresh"]] * (capture["fresh"] != "nouveau") + alerts
        after.update(full=[[0, 0, after["width"], after["seen"]]], dashed=[])
        note = " ; ".join(alerts) or "Écran neuf : il n'existe pas avant."
        return (title, " ; ".join(["après seul" if capture["fresh"] != "nouveau" else "écran neuf", *alerts]), "ko" if alerts else "changed"), [view(title, capture, None, after, note)], bool(alerts)
    a, b = Page(before["files"]), Page(after["files"])
    for leaf in capture["leaves"]:
        if looks_different(a, b, leaf, capture["scale"]):
            before["dashed"].append([*leaf[:2], *leaf[4:]])
            after["dashed"].append(leaf[2:])
    if capture.get("font"):
        capture["notes"].insert(0, capture["font"])
        if not any(side[kind] for side in (before, after) for kind in ("full", "dashed")):
            for side in (before, after):
                side["dashed"].append([0, 0, side["width"], side["seen"]])
    alerts += [capture["hidden"]] if capture.get("hidden") else []
    notes = [*alerts, *capture["notes"]]
    whole = view(title, capture, before, after, " ; ".join(notes))
    near = [view(f"{title}, amené à l'écran ({n})", {**capture, "links": []}, shot["before"], shot["after"], "Plus loin dans une liste ou une fenêtre qui défile.")
            for n, shot in enumerate(capture["near"], 1)]
    if whole["fa"] or whole["fb"]:
        views = [whole, *near]
    else:  # nothing to see in the whole page: what was brought into view comes first
        whole["n"] = " ; ".join(["Rien ne change dans ce qui se voit à l'ouverture : voir « amené à l'écran »", *notes])
        views = [*near, whole] if near else []
    full, dashed = (max(sum(f[4] == kind for f in whole[side]) for side in ("fa", "fb")) for kind in (0, 1))
    said = [f"{full} changement(s)"] * bool(full) + [f"{dashed} déplacement(s)"] * bool(dashed) + [f"{len(capture['near'])} hors de vue"] * bool(capture["near"])
    kind = "ko" if alerts else "changed" if views else "note" if notes else "ok"
    return (title, " ; ".join([", ".join(said) or "identique", *notes]), kind), views, bool(alerts)


def main(folder):
    data = json.loads((folder / "captures.json").read_text())
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(compare, data["captures"]))
    lines = [line for line, _, _ in results]
    views = [shown for _, several, _ in results for shown in several]
    changed = sum(bool(several) for _, several, _ in results)
    doubts = sum(doubt for _, _, doubt in results)
    if data["touched"] and not views:
        doubts += 1
        lines.insert(0, ("À VÉRIFIER", f"{len(data['touched'])} fichier(s) d'affichage modifié(s) ({', '.join(data['touched'][:4])}) "
                         "mais aucun écran comparé ne change : un écran manque peut-être", "ko"))
    if data["named"]:
        doubts += len(data["named"])
        lines.insert(0, ("Écrans changés non montrés", ", ".join(data["named"]), "ko"))
    if data["unread"]:
        doubts += 1
        lines.insert(0, ("Écrans trouvés seuls", f"NON COMPARÉ : {len(data['unread'])} ({', '.join(data['unread'][:4])})", "ko"))
    if data["oneServer"]:
        lines.append(("Serveur", "le second démarrage a échoué : une heure affichée par le serveur peut paraître changée", "note"))
    if data["found"] > data["tried"] > 0:  # none tried: the settings say so on purpose
        doubts += 1
        lines.insert(0, ("Liens non suivis", f"{data['found'] - data['tried']} sur {data['found']}", "ko"))
    if data["dead"]:
        lines.append(("Liens sans page", ", ".join(data["dead"][:8]), "note"))
    if data["found"]:
        lines.append(("Écrans non déclarés", f"{data['tried']} lus sur {data['found']} liens trouvés, les autres écrans lus sans différence relevée", "note"))

    lines.sort(key=lambda line: line[2] != "ko")
    order = list(NAMES)
    views.sort(key=lambda v: order.index(v["p"]))
    text = html.escape
    fill = {
        "TITLE": text(data["title"]),
        "RESULT": f"{changed} vue(s) changée(s) sur {len(results)}" + (f", {doubts} à revoir" if doubts else ""),
        "NONE": "Aucune vue changée." if not doubts else "Rien à montrer : voir ci-dessus ce qui n'a pas pu être comparé.",
        "ALERTS": "".join(f'<p class="ko">{text(t)} : {text(v)}</p>' for t, v, c in lines if c == "ko"),
        "LIST": "".join(f'<li class="{c}">{text(t)} : {text(v)}</li>' for t, v, c in lines),
        "TOTAL": str(len(results)),
        "DATA": json.dumps(views).replace("<", "\\u003c"),
    }
    template = pathlib.Path(__file__).with_name("page.html").read_text()
    (folder / "page.html").write_text(re.sub(r"@@([A-Z]+)@@", lambda m: fill[m[1]], template))
    head = (f"{data['title']} : {changed} vue(s) changée(s) sur {len(results)}" + (f", {doubts} à revoir" if doubts else "")
            + f" ; {data['base']} → {data['head']} fusionnée ; {time.time() - data['started'] / 1000:.0f} s en tout")
    summary = "\n".join([head, *(f"- {t} : {v}" for t, v, _ in lines)]) + "\n"
    (folder / "summary.txt").write_text(summary)
    print(summary, end="")
    return 3 if doubts else 0


if __name__ == "__main__":
    sys.exit(main(pathlib.Path(sys.argv[1])))
