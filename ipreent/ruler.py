"""A millimetre ruler printed along the paper, for measuring things and for timing the printer on video.

Everything is drawn here as plain geometry (seven-segment digits, no fonts), so the PC and the phone
print exactly the same dots: android/.../Ruler.kt is a line-by-line port and both test suites check
the same numbers (tests/test_ruler.py ↔ RulerTest.kt).

Accuracy:
- Across the paper the head's dots are fixed: 8 per mm on the usual 58 mm printers (protocol.dots_per_mm).
- Along the paper each printed row moves the paper one motor step, nominally the same 1/8 mm. Every tick
  is placed at round(mm × rows per mm) on its own, so rounding never adds up along the ruler: each mark
  is within half a row (1/16 mm) of where it should be. What the motor really feeds per row can differ a
  little between printers; `measured` corrects it: print a 100 mm ruler, measure it with a good ruler,
  and pass what you read (98.5 means the paper moved 1.5 % less than nominal, so rows are spread out).

Timing on video: the "timing track" (two columns of blocks that switch every millimetre) and the big
centimetre numbers make it easy to read, frame by frame, how many millimetres came out between two
frames: speed = mm / (frame difference / frame rate).

Below the ruler are the measuring templates (grid, rectangle, hole & bolt gauge, ring sizer, protractor) and the
drilling guides (one hole, two holes, a row, four corners, a bolt circle, a hole grid), drawn with the same rules:
shape_rows(kind, ...).
"""
import math
from dataclasses import dataclass, replace

from PIL import Image

from .protocol import dots_per_mm

DEFAULT_MM = 100
MIN_MM, MAX_MM = 10, 1000
DEFAULT_MEASURED = 100.0                  # what a printed 100 mm measured: 100 = no correction
MIN_MEASURED, MAX_MEASURED = 90.0, 110.0

# Seven segments: a top, b top right, c bottom right, d bottom, e bottom left, f top left, g middle.
SEGMENTS = ("abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcdfg")


def _half_up(v):
    """Round like Kotlin's Math.round (Python's round() goes to even)."""
    return math.floor(v + 0.5)


def clamp_length(mm):
    return min(MAX_MM, max(MIN_MM, int(mm)))


def clamp_measured(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return DEFAULT_MEASURED
    return DEFAULT_MEASURED if v != v else min(MAX_MEASURED, max(MIN_MEASURED, v))


def rows_per_mm(dpi, measured=DEFAULT_MEASURED):
    """Paper rows per real millimetre, after the feed correction."""
    return dots_per_mm(dpi) * 100.0 / clamp_measured(measured)


class _Canvas:
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.px = [bytearray(width) for _ in range(height)]

    def fill(self, x0, y0, x1, y1):
        """Black rectangle [x0, x1) × [y0, y1), clipped to the canvas."""
        x0, x1 = max(0, x0), min(self.w, x1)
        for y in range(max(0, y0), min(self.h, y1)):
            if x1 > x0:
                self.px[y][x0:x1] = b"\x01" * (x1 - x0)

    def digit(self, d, x, y, w, h, s):
        segs = SEGMENTS[d]
        mid = y + (h - s) // 2
        half = y + h // 2
        if "a" in segs: self.fill(x, y, x + w, y + s)
        if "d" in segs: self.fill(x, y + h - s, x + w, y + h)
        if "g" in segs: self.fill(x, mid, x + w, mid + s)
        if "f" in segs: self.fill(x, y, x + s, half + s // 2)
        if "b" in segs: self.fill(x + w - s, y, x + w, half + s // 2)
        if "e" in segs: self.fill(x, half - s // 2, x + s, y + h)
        if "c" in segs: self.fill(x + w - s, half - s // 2, x + w, y + h)

    def number(self, n, cx, cy, w, h, s, gap):
        """n centred on (cx, cy)."""
        text = str(n)
        total = len(text) * w + (len(text) - 1) * gap
        x = cx - total // 2
        for i, ch in enumerate(text):
            self.digit(int(ch), x + i * (w + gap), cy - h // 2, w, h, s)


class Layout:
    """Where everything goes, in dots and rows. `scale` keeps the sizes in mm on 300 dpi printers."""

    def __init__(self, width, dpi, length_mm=DEFAULT_MM, measured=DEFAULT_MEASURED):
        self.width = width
        self.dpmm = dots_per_mm(dpi)
        self.length = clamp_length(length_mm)
        self.k = rows_per_mm(dpi, measured)
        s = self.dpmm / 8.0
        self.r = lambda v: max(1, _half_up(v * s))
        r = self.r
        self.thick = r(2)                           # every tick and line is 2 dots (1/4 mm) thick
        self.top = r(8)                             # the scale across the paper starts here
        self.origin = self.top + self.thick + r(48)  # row of the 0 mm line of the ruler along the paper
        self.bottom = r(64)                          # room for the last number, under the end line

    def tick(self, mm):
        """Top row of the tick at `mm` along the paper (each one rounded on its own)."""
        return self.origin + _half_up(mm * self.k)

    def height(self):
        return self.tick(self.length) + self.thick + self.bottom


def rows(width, dpi, length_mm=DEFAULT_MM, measured=DEFAULT_MEASURED):
    """The ruler as rows of 0/1 dots (1 = black), `width` dots wide."""
    lay = Layout(width, dpi, length_mm, measured)
    r, t, w = lay.r, lay.thick, width
    c = _Canvas(w, lay.height())

    # Across the paper: a baseline with a tick every mm (longer every 5 and 10), numbered in cm.
    y = lay.top
    c.fill(0, y, w, y + t)
    mm = 0
    while True:
        x = _half_up(mm * lay.dpmm)
        if x > w - 1:
            break
        x = min(x, w - t)
        long = r(32) if mm % 10 == 0 else r(20) if mm % 5 == 0 else r(12)
        c.fill(x, y + t, x + t, y + t + long)
        if mm % 10 == 0 and x + r(4) + r(10) <= w:
            c.digit(mm // 10 % 10, x + r(4), y + t + r(14), r(10), r(16), r(2))
        mm += 1

    # Along the paper: ticks on both edges, a full line at 0 and at the end, numbers every cm,
    # a dashed guide across at every cm and the timing track (blocks switching every mm).
    short, mid, long = r(24), r(40), r(64)
    track = (r(72), r(88))
    dw, dh, ds, gap = r(26), r(44), r(5), r(8)
    for mm in range(lay.length + 1):
        p = lay.tick(mm)
        if mm in (0, lay.length):
            c.fill(0, p, w, p + t)
        else:
            n = long if mm % 10 == 0 else mid if mm % 5 == 0 else short
            c.fill(0, p, n, p + t)
            c.fill(w - n, p, w, p + t)
        if mm < lay.length and mm % 2 == 0:
            q = lay.tick(mm + 1)
            c.fill(track[0], p, track[1], q)
            c.fill(w - track[1], p, w - track[0], q)
        if mm % 10 == 0:                            # the number sits just under its tick, like a tape measure
            c.number(mm // 10, w // 2, p + t + r(6) + dh // 2, dw, dh, ds, gap)
            if 0 < mm < lay.length:
                x0, x1 = track[1] + r(8), w - track[1] - r(8)
                for x in range(x0, x1, r(8)):
                    c.fill(x, p, min(x + r(4), x1), p + 1)
    return [list(row) for row in c.px]


def image(width, dpi, length_mm=DEFAULT_MM, measured=DEFAULT_MEASURED):
    """The ruler as a black-and-white PIL image ("L"), for the print and preview paths."""
    rs = rows(width, dpi, length_mm, measured)
    img = Image.new("L", (width, len(rs)), 255)
    img.putdata([0 if v else 255 for row in rs for v in row])
    return img


# ---- Measuring templates: rectangle, grid, hole gauge, ring sizer, protractor -------------------------------
# Same rules as the ruler: plain geometry, no fonts, mm across = dots / dots_per_mm, mm along = rows / rows_per_mm
# (so the feed correction applies to them too), and only + - * / sqrt on doubles, which IEEE rounds the same in
# Python and Kotlin, so both apps print the same dots. Circles and the protractor are tested pixel by pixel in mm.

KINDS = ("ruler", "rectangle", "grid", "holes", "rings", "protractor",
         "hole", "pair", "row", "corners", "circle", "holegrid")
# What the Measurements gallery shows, in this order: measuring templates, then drilling guides.
GALLERY = (("measure", ("ruler", "grid", "rectangle", "protractor", "holes", "rings")),
           ("drill", ("hole", "pair", "row", "corners", "circle", "holegrid")))
MIN_SIDE = 5.0                             # smallest rectangle side, mm
DEFAULT_RECT = (40.0, 60.0)                # width across × length along the paper, mm
# Hole & bolt gauge: drill bits and metric bolts (M3 = 3 mm), diameter in mm.
HOLES = (1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 6.5, 7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24)
# Ring sizer: US sizes; inner diameter = 11.63 + 0.8128 × US mm, EU (ISO 8653) = inner circumference in mm.
RING_SIZES = tuple(3 + i / 2 for i in range(21))      # US 3 to 13 in half sizes
GLYPHS = {**{str(d): s for d, s in enumerate(SEGMENTS)}, "U": "bcdef", "S": "afgcd", "E": "adefg"}


def ring_diameter(us):
    return 11.63 + 0.8128 * us


def head_mm(width, dpi):
    """How wide the print head prints, in mm (the ruler's scale across the paper shows the same)."""
    return width / dots_per_mm(dpi)


def clamp_side(v, hi):
    """A side in mm, to 0.1 mm, between MIN_SIDE and hi."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = MIN_SIDE
    if v != v:
        v = MIN_SIDE
    v = _half_up(min(max(v, 0.0), 10000.0) * 10) / 10
    return min(max(v, MIN_SIDE), math.floor(hi * 10) / 10)


def clamp_rect(w, h, width, dpi):
    """Width across (up to the print head) and length along the paper (up to MAX_MM)."""
    return clamp_side(w, head_mm(width, dpi)), clamp_side(h, MAX_MM)


def mm_text(v):
    """25.4 → "25.4", 40.0 → "40" (to 0.1 mm, the same in both apps)."""
    t = _half_up(v * 10)
    return str(t // 10) + ("" if t % 10 == 0 else "." + str(t % 10))


class _Sheet(_Canvas):
    """A canvas that knows millimetres: x = dots across, y = rows along the paper from `origin`."""

    def __init__(self, width, dpi, measured):
        self.dpmm = dots_per_mm(dpi)
        self.k = rows_per_mm(dpi, measured)
        s = self.dpmm / 8.0
        self.r = lambda v: max(1, _half_up(v * s))
        self.thick = self.r(2)
        self.origin = self.r(16)                         # 2 mm of white before the drawing
        self.bottom = self.r(16)
        self.dw, self.dh, self.ds, self.gap = self.r(10), self.r(16), self.r(2), self.r(4)   # small digits, 2 mm tall
        super().__init__(width, 0)

    def size(self, height):
        self.h = height
        self.px = [bytearray(self.w) for _ in range(height)]

    def row(self, mm):
        return self.origin + _half_up(mm * self.k)

    def col(self, mm):
        return _half_up(mm * self.dpmm)

    def clear(self, x0, y0, x1, y1):
        x0, x1 = max(0, x0), min(self.w, x1)
        for y in range(max(0, y0), min(self.h, y1)):
            if x1 > x0:
                self.px[y][x0:x1] = bytes(x1 - x0)

    def text_width(self, text):
        adv = [self.ds if ch == "." else self.dw // 2 if ch == " " else self.dw for ch in text]
        return sum(adv) + (len(text) - 1) * self.gap

    def text(self, text, cx, cy):
        """Small seven-segment text (digits, '.', ' ', U, S, E) centred on (cx, cy)."""
        x, y = cx - self.text_width(text) // 2, cy - self.dh // 2
        for ch in text:
            if ch == ".":
                self.fill(x, y + self.dh - self.ds, x + self.ds, y + self.dh)
                x += self.ds + self.gap
            elif ch == " ":
                x += self.dw // 2 + self.gap
            else:
                self.glyph(GLYPHS[ch], x, y, self.dw, self.dh, self.ds)
                x += self.dw + self.gap

    def glyph(self, segs, x, y, w, h, s):
        mid, half = y + (h - s) // 2, y + h // 2
        if "a" in segs: self.fill(x, y, x + w, y + s)
        if "d" in segs: self.fill(x, y + h - s, x + w, y + h)
        if "g" in segs: self.fill(x, mid, x + w, mid + s)
        if "f" in segs: self.fill(x, y, x + s, half + s // 2)
        if "b" in segs: self.fill(x + w - s, y, x + w, half + s // 2)
        if "e" in segs: self.fill(x, half - s // 2, x + s, y + h)
        if "c" in segs: self.fill(x + w - s, half - s // 2, x + w, y + h)

    def ring(self, cx, cy, a, b, right_only=False):
        """Black where a ≤ distance ≤ b mm from (cx dots, cy rows), measured in mm; only x ≥ cx if right_only."""
        for y in range(max(0, int(math.floor(cy - b * self.k)) - 1), min(self.h, int(math.ceil(cy + b * self.k)) + 2)):
            dy = (y + 0.5 - cy) / self.k
            if dy * dy > b * b:
                continue
            hb = math.sqrt(b * b - dy * dy) * self.dpmm
            x0 = max(0, int(math.ceil(cx - hb - 0.5)))
            x1 = min(self.w - 1, int(math.floor(cx + hb - 0.5)))
            if right_only:
                x0 = max(x0, int(math.ceil(cx - 0.5)))
            ha = math.sqrt(a * a - dy * dy) * self.dpmm if dy * dy < a * a else -1.0
            px = self.px[y]
            for x in range(x0, x1 + 1):
                if ha < 0 or abs(x + 0.5 - cx) >= ha:
                    px[x] = 1

    def ray(self, cx, cy, ux, uy, r0, r1):
        """A line along the unit vector (ux, uy) from r0 to r1 mm away from (cx, cy), thick dots wide."""
        half = self.thick / 2 / self.dpmm
        xs = [cx + r * ux * self.dpmm for r in (r0, r1)]
        ys = [cy + r * uy * self.k for r in (r0, r1)]
        for y in range(max(0, int(math.floor(min(ys))) - self.thick), min(self.h, int(math.ceil(max(ys))) + self.thick)):
            dy = (y + 0.5 - cy) / self.k
            px = self.px[y]
            for x in range(max(0, int(math.floor(min(xs))) - self.thick), min(self.w, int(math.ceil(max(xs))) + self.thick)):
                dx = (x + 0.5 - cx) / self.dpmm
                along = dx * ux + dy * uy
                if r0 <= along <= r1 and abs(dx * uy - dy * ux) <= half:
                    px[x] = 1

    def hbar(self, y, x0, x1):
        """A solid line across, `thick` rows centred on row y (exact), from dot x0 to x1."""
        top = _half_up(y - self.thick / 2)
        self.fill(_half_up(x0), top, _half_up(x1), top + self.thick)

    def vbar(self, x, y0, y1):
        """A solid line along, `thick` dots centred on dot x (exact), from row y0 to y1."""
        left = _half_up(x - self.thick / 2)
        self.fill(left, _half_up(y0), left + self.thick, _half_up(y1))

    def hdash(self, y, x0, x1):
        """A thin dashed guide across through row y, from dot x0 to x1."""
        row, on, period = int(math.floor(y)), self.r(6), self.r(12)
        x = int(x0)
        while x < x1:
            self.fill(x, row, min(x + on, int(x1)), row + 1)
            x += period

    def vdash(self, x, y0, y1):
        """A thin dashed guide along through dot x, from row y0 to y1."""
        col, on, period = int(math.floor(x)), self.r(6), self.r(12)
        y = int(y0)
        while y < y1:
            self.fill(col, y, col + 1, min(y + on, int(y1)))
            y += period

    def dot(self, x, y, avoid=()):
        """A small square on (x dots, y rows), unless it falls within r mm of one of the (x, y, r) in avoid."""
        for ax, ay, ar in avoid:
            dx, dy = (x - ax) / self.dpmm, (y - ay) / self.k
            if dx * dx + dy * dy < ar * ar:
                return
        px, py = int(math.floor(x)) - self.thick // 2, int(math.floor(y)) - self.thick // 2
        self.fill(px, py, px + self.thick, py + self.thick)

    def dotted(self, x0, y0, x1, y1, avoid=()):
        """A dotted line, a dot every millimetre, between two points (dots, rows), ends left out."""
        lx, ly = (x1 - x0) / self.dpmm, (y1 - y0) / self.k
        n = int(math.sqrt(lx * lx + ly * ly))
        for i in range(1, n):
            self.dot(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, avoid)

    def mark(self, x, y, d):
        """A hole to drill, centred on (x dots, y rows) exactly: a circle whose line's inner edge is Ø d mm (so the
        bit just covers the white) and a cross through the centre, reaching ARM mm past the circle."""
        line = self.thick / self.dpmm
        self.ring(x, y, d / 2, d / 2 + line)
        reach = d / 2 + line + ARM
        self.hbar(y, x - reach * self.dpmm, x + reach * self.dpmm)
        self.vbar(x, y - reach * self.k, y + reach * self.k)

    def cross(self, x, y, arm):
        """A plain cross, arm mm each way: the centre of a pattern without a centre hole."""
        self.hbar(y, x - arm * self.dpmm, x + arm * self.dpmm)
        self.vbar(x, y - arm * self.k, y + arm * self.k)

    def rows(self):
        return [list(row) for row in self.px]


def _rectangle(c, w_mm, h_mm):
    """An outline whose outer edges are w_mm across and h_mm along, centred, with a centre cross and its sizes."""
    t, r = c.thick, c.r
    wd = c.col(w_mm)
    x0 = (c.w - wd) // 2
    x1 = x0 + wd
    y0, y1 = c.row(0), c.row(h_mm)
    c.size(y1 + c.bottom)
    c.fill(x0, y0, x1, y0 + t)
    c.fill(x0, y1 - t, x1, y1)
    c.fill(x0, y0, x0 + t, y1)
    c.fill(x1 - t, y0, x1, y1)
    cx, cy, arm = (x0 + x1) // 2, (y0 + y1) // 2, r(16)
    c.fill(cx - arm, cy - t // 2, cx + arm, cy - t // 2 + t)
    c.fill(cx - t // 2, cy - arm, cx - t // 2 + t, cy + arm)
    inner = (x0 + t + r(4), x1 - t - r(4))               # room for labels inside the outline
    top = y0 + t + r(4)
    label = mm_text(w_mm)
    if c.text_width(label) <= inner[1] - inner[0] and top + c.dh <= cy - arm - r(4):
        c.text(label, cx, top + c.dh // 2)
    label = mm_text(h_mm)
    lw = c.text_width(label)
    if inner[0] + lw <= cx - arm - r(4) and top + c.dh + r(4) <= cy - c.dh // 2:
        c.text(label, inner[0] + lw // 2, cy)


def _grid(c, length):
    """1 mm grid (dotted), solid every 5 mm, thick every 10 mm, centimetres numbered along the left edge."""
    t, w = c.thick, c.w
    y0, y1 = c.row(0), c.row(length)
    c.size(y1 + t + c.bottom)
    mm = 0
    while True:
        x = c.col(mm)
        if x > w - 1:
            break
        th = t if mm % 10 == 0 else 1
        x = min(x, w - th)
        for y in range(y0, y1 + t):
            if mm % 5 == 0 or (y - y0) % 2 == 0:
                c.px[y][x:x + th] = b"\x01" * th
        mm += 1
    for mm in range(length + 1):
        p = c.row(mm)
        th = t if mm % 10 == 0 else 1
        if mm % 5 == 0:
            c.fill(0, p, w, p + th)
        else:
            row = c.px[p]
            for x in range(0, w, 2):
                row[x] = 1
    for mm in range(10, length, 10):                     # the cm number in a white box just after its line
        p = c.row(mm) + t
        label = str(mm // 10)
        x0 = c.col(1) + 1
        c.clear(x0, p, x0 + c.text_width(label) + 2 * c.r(2), p + c.dh + 2 * c.r(2))
        c.text(label, x0 + c.r(2) + c.text_width(label) // 2, p + c.r(2) + c.dh // 2)


def _circles(c, items):
    """Circles laid out in rows across the paper: items = (diameter mm, label lines). The inner edge of each
    circle's line is the diameter, so a bolt, drill bit or ring of that size just covers the white inside."""
    t, r = c.thick, c.r
    margin, space = r(16), r(24)                          # 2 mm from the edges, 3 mm between circles
    line_mm = t / c.dpmm
    cells = []
    for d, labels in items:
        dd = c.col(d) + 2 * t                             # outer size in dots
        cells.append((d, labels, max(dd, max(c.text_width(s) for s in labels)), dd))
    rows, cur, used = [], [], 0
    for cell in cells:
        need = cell[2] if not cur else used + space + cell[2]
        if cur and need > c.w - 2 * margin:
            rows.append(cur)
            cur, need = [], cell[2]
        cur.append(cell)
        used = need
    if cur:
        rows.append(cur)
    # Heights in mm along the paper: circles, then their labels.
    y = 0.0
    plan = []
    for row_ in rows:
        dmax = max(cell[0] for cell in row_) + 2 * line_mm
        nlab = max(len(cell[1]) for cell in row_)
        plan.append((row_, y, dmax))
        y += dmax + 1.0 + nlab * (c.dh / c.k + 1.0) + 2.0
    c.size(c.row(y) + c.bottom)
    for row_, top, dmax in plan:
        total = sum(cell[2] for cell in row_) + space * (len(row_) - 1)
        x = (c.w - total) // 2
        cy = c.origin + (top + dmax / 2) * c.k
        for d, labels, cw, dd in row_:
            cx = x + cw / 2
            c.ring(cx, cy, d / 2, d / 2 + line_mm)
            ly = c.row(top + dmax + 1.0)
            for s in labels:
                c.text(s, int(cx), ly + c.dh // 2)
                ly += c.dh + _half_up(1.0 * c.k)
            x += cw + space


def _protractor(c, head):
    """A half protractor: centre 3 mm from the left edge, baseline along the paper, 0° towards the start,
    a tick every degree (longer every 5 and 10), numbered every 10°."""
    t, r = c.thick, c.r
    R = math.floor(head - 5)
    cx = c.col(3)
    cy = c.row(R)
    c.size(c.row(2 * R) + t + c.bottom)
    c.fill(cx - t // 2, c.row(0) - r(8), cx - t // 2 + t, c.row(2 * R) + r(8))       # baseline, 1 mm past both ends
    c.ring(cx, cy, R - t / c.dpmm, R, right_only=True)
    for deg in range(181):
        a = deg * math.pi / 180
        ux, uy = math.sin(a), -math.cos(a)
        n = 5.0 if deg % 10 == 0 else 3.5 if deg % 5 == 0 else 2.0
        c.ray(cx, cy, ux, uy, R - n, R)
        if deg == 90:
            c.ray(cx, cy, ux, uy, 0.0, R)
        if deg % 10 == 0:
            label = str(deg)
            at = R - 5.0 if deg in (0, 180) else R - 9.0      # 0 and 180 beside the baseline's ends
            lx = _half_up(cx + at * ux * c.dpmm)
            ly = _half_up(cy + at * uy * c.k)
            lx = max(lx, cx + t + r(4) + c.text_width(label) // 2)
            if deg == 90:                                 # above the 90° line, not on it
                ly -= c.dh // 2 + t + r(4)
            c.text(label, lx, ly)


# ---- Drilling guides: tape the strip to the wall or the board and drill through the crosses -------------------
# Holes run along the paper (any length) and across it (up to the print head). Every hole is a circle whose line's
# inner edge is the bit's Ø plus a cross through its exact centre; dashed or dotted guides join them so the strip can
# be levelled or squared. Distances can be given between centres, between the holes' edges (the gap), over the
# outside edges, or from the first centre to the last; labels always show the centre-to-centre distance.

ARM = 3.0                                  # a hole's cross reaches this far past its circle, mm
MODES = ("centres", "edges", "outside", "span")
MIN_D, MAX_D = 0.5, 40.0                   # hole Ø, mm


def _mm(v, lo, hi):
    """A size in mm, to 0.1 mm, between lo and hi."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = lo
    if v != v:
        v = lo
    return min(max(_half_up(min(max(v, -10000.0), 10000.0) * 10) / 10, lo), hi)


def _count(v, lo, hi):
    try:
        v = int(v)
    except (TypeError, ValueError):
        v = lo
    return min(max(v, lo), hi)


@dataclass(frozen=True)
class Drill:
    """Everything the drilling guides (and the hole gauge's range) can be told. Each guide reads only its own."""
    d: float = 6.0             # hole Ø = the drill bit, mm
    edge: float = 0.0          # one/two holes, row: from a cut line along the side to the holes; 0 = centred
    start: float = 0.0         # one/two holes, row: from a cut line across the top to the first hole; 0 = no line
    mode: str = "centres"      # how pair, pitch, across and along are measured (MODES)
    pair: float = 96.0         # two holes: the distance (96 mm = a common cabinet handle)
    count: int = 5             # row: how many holes
    pitch: float = 32.0        # row: the distance (32 mm = the cabinet shelf-pin system)
    across: float = 30.0       # four corners: the rectangle
    along: float = 60.0
    centre: float = 0.0        # four corners, bolt circle: Ø of a hole in the middle; 0 = none
    pcd: float = 36.0          # bolt circle: diameter through the hole centres
    bolts: int = 6             # bolt circle: how many holes
    turn: bool = False         # bolt circle: turned half a step (a gap on the centre line instead of a hole)
    cols: int = 3              # hole grid
    rows: int = 4
    step_x: float = 10.0       # hole grid: centre to centre across and along
    step_y: float = 10.0
    gauge_from: float = 1.0    # hole gauge: only the sizes from .. to
    gauge_to: float = 24.0

    def clamped(self):
        return replace(
            self, d=_mm(self.d, MIN_D, MAX_D), edge=_mm(self.edge, 0.0, MAX_MM), start=_mm(self.start, 0.0, MAX_MM),
            mode=self.mode if self.mode in MODES else "centres", pair=_mm(self.pair, 0.0, MAX_MM),
            count=_count(self.count, 2, 50), pitch=_mm(self.pitch, 0.0, MAX_MM), across=_mm(self.across, 0.0, MAX_MM),
            along=_mm(self.along, 0.0, MAX_MM), centre=_mm(self.centre, 0.0, MAX_D), pcd=_mm(self.pcd, 1.0, MAX_MM),
            bolts=_count(self.bolts, 2, 24), turn=bool(self.turn), cols=_count(self.cols, 1, 20),
            rows=_count(self.rows, 1, 50), step_x=_mm(self.step_x, 0.0, MAX_MM), step_y=_mm(self.step_y, 0.0, MAX_MM),
            gauge_from=_mm(self.gauge_from, MIN_D, MAX_D), gauge_to=_mm(self.gauge_to, MIN_D, MAX_D))


DEFAULT_DRILL = Drill()
# What the gallery's thumbnails show: small enough that the whole idea fits a square.
THUMB_DRILL = Drill(d=5.0, pair=24.0, count=4, pitch=10.0, across=26.0, along=22.0, centre=6.0, pcd=30.0, bolts=6,
                    cols=3, rows=3, step_x=12.0, step_y=10.0, gauge_to=10.0)


def spacing(v, mode, d, n):
    """Centre-to-centre distance between neighbours of n holes of Ø d, from a distance v measured as `mode`."""
    if mode == "edges":
        return v + d
    if mode == "outside":
        return (v - d) / (n - 1)
    if mode == "span":
        return v / (n - 1)
    return v


def gauge_sizes(dr):
    """The hole gauge's sizes between gauge_from and gauge_to (that one size if none of HOLES is in the range)."""
    lo, hi = min(dr.gauge_from, dr.gauge_to), max(dr.gauge_from, dr.gauge_to)
    return [h for h in HOLES if lo <= h <= hi] or [lo]


def _line_count(kind, dr):
    return {"hole": 1, "pair": 2}.get(kind, dr.count)


def _line_pitch(kind, dr):
    if kind == "hole":
        return 0.0
    if kind == "pair":
        return spacing(dr.pair, dr.mode, dr.d, 2)
    return spacing(dr.pitch, dr.mode, dr.d, dr.count)


def _layout(kind, dr, line):
    """(width across, length along) in mm that a drilling guide needs; line = the width of a line in mm."""
    R = dr.d / 2 + line
    reach = R + ARM
    rc = dr.centre / 2 + line if dr.centre > 0 else 0.0
    if kind in ("hole", "pair", "row"):
        n, pitch = _line_count(kind, dr), _line_pitch(kind, dr)
        y0 = dr.start if dr.start > 0 else reach + 1.0
        return (1.0 + dr.edge + R if dr.edge > 0 else 2 * R), y0 + (n - 1) * pitch + reach + 1.0
    if kind == "corners":
        a, b = spacing(dr.across, dr.mode, dr.d, 2), spacing(dr.along, dr.mode, dr.d, 2)
        return max(a + 2 * R, 2 * rc), 2 * (reach + 1.0) + b
    if kind == "circle":
        return max(dr.pcd + 2 * R, 2 * rc), dr.pcd + 2 * (reach + 1.0) + 4.0
    return (dr.cols - 1) * dr.step_x + 2 * R, 2 * (reach + 1.0) + (dr.rows - 1) * dr.step_y      # holegrid


def drill_check(kind, dr, width, dpi):
    """Why a drilling guide can't be printed as asked, or None: ("overlap",) when holes run into each other,
    ("wide", need_mm, head_mm) when it doesn't fit across the print head, ("long",) past MAX_MM along."""
    dr = dr.clamped()
    d = dr.d
    if kind in ("pair", "row") and _line_pitch(kind, dr) < d:
        return ("overlap",)
    if kind == "corners":
        a, b = spacing(dr.across, dr.mode, d, 2), spacing(dr.along, dr.mode, d, 2)
        if a < d or b < d or (dr.centre > 0 and math.sqrt(a * a + b * b) / 2 < (d + dr.centre) / 2):
            return ("overlap",)
    if kind == "circle" and (dr.pcd * math.sin(math.pi / dr.bolts) < d
                             or (dr.centre > 0 and dr.pcd / 2 < (d + dr.centre) / 2)):
        return ("overlap",)
    if kind == "holegrid" and ((dr.cols > 1 and dr.step_x < d) or (dr.rows > 1 and dr.step_y < d)):
        return ("overlap",)
    head = head_mm(width, dpi)
    need, length = _layout(kind, dr, max(1, _half_up(2 * dots_per_mm(dpi) / 8.0)) / dots_per_mm(dpi))
    if need > head:
        return ("wide", _half_up(need * 10) / 10, math.floor(head * 10) / 10)
    if length > MAX_MM + 50:                    # the holes span up to MAX_MM; the margins round them are < 50 mm
        return ("long",)
    return None


def _spacing_labels(c, xs, ys, R, across, along):
    """The centre-to-centre distances: across above the first row between its first two holes, along beside the
    first column between its first two holes; each only where it fits between the circles."""
    t, r = c.thick, c.r
    if len(xs) >= 2:
        label = mm_text(across)
        if c.text_width(label) + 2 * r(4) <= xs[1] - xs[0] - 2 * R * c.dpmm:
            c.text(label, _half_up((xs[0] + xs[1]) / 2), _half_up(ys[0]) - t - r(4) - c.dh // 2)
    if len(ys) >= 2:
        label = mm_text(along)
        tw = c.text_width(label)
        if c.dh + 2 * r(4) <= ys[1] - ys[0] - 2 * R * c.k:
            lx = _half_up(xs[0]) + t + r(8) + tw // 2
            if lx + tw // 2 > c.w:
                lx = _half_up(xs[0]) - t - r(8) - tw // 2
            c.text(label, lx, _half_up((ys[0] + ys[1]) / 2))


def _line_holes(c, dr, n, pitch):
    """n holes in a line along the paper, pitch mm apart: one hole, two holes, a row. With `edge`, a cut line runs
    along the left side and the holes are that far from it (else they are centred across); with `start`, a cut line
    runs across the top and the first hole is that far from it. Cut along the line and butt it against the edge."""
    t, r, d = c.thick, c.r, dr.d
    R = d / 2 + t / c.dpmm
    y0 = dr.start if dr.start > 0 else R + ARM + 1.0
    c.size(c.row(y0 + (n - 1) * pitch + R + ARM + 1.0) + c.bottom)
    side = c.col(1.0)                                     # inner edge of the side cut line
    x = side + dr.edge * c.dpmm if dr.edge > 0 else c.w / 2
    ys = [c.origin + (y0 + i * pitch) * c.k for i in range(n)]
    if dr.start > 0:
        c.fill(0, c.origin - t, c.w, c.origin)
    if dr.edge > 0:
        c.fill(side - t, 0, side, c.h)
    c.vdash(x, c.origin if dr.start > 0 else 0, c.h)     # the centre line, to line up with a pencil mark
    if n <= 2:
        for y in ys:
            c.hdash(y, side if dr.edge > 0 else 0, c.w)
    for y in ys:
        c.mark(x, y, d)
    _spacing_labels(c, [x], ys, R, 0.0, pitch)
    if dr.edge > 0:                                       # the distance to the side, above the first cross
        label = mm_text(dr.edge)
        room = x - R * c.dpmm - side
        ly = _half_up(ys[0]) - t - r(4) - c.dh // 2
        if c.text_width(label) + 2 * r(4) <= room and ly - c.dh // 2 >= (c.origin if dr.start > 0 else 0) + r(2):
            c.text(label, _half_up(side + room / 2), ly)
    if dr.start > 0:                                      # the distance to the top, beside the centre line
        label = mm_text(dr.start)
        tw = c.text_width(label)
        room = ys[0] - R * c.k - c.origin
        if c.dh + 2 * r(4) <= room:
            lx = _half_up(x) + t + r(8) + tw // 2
            if lx + tw // 2 > c.w:
                lx = _half_up(x) - t - r(8) - tw // 2
            c.text(label, lx, _half_up(c.origin + room / 2))


def _corners(c, dr):
    """Four holes on the corners of a rectangle (across × along), its outline and diagonals dotted, and a hole or a
    cross where the diagonals meet."""
    t, d = c.thick, dr.d
    line = t / c.dpmm
    R = d / 2 + line
    a, b = spacing(dr.across, dr.mode, d, 2), spacing(dr.along, dr.mode, d, 2)
    y0 = R + ARM + 1.0
    c.size(c.row(_layout("corners", dr, line)[1]) + c.bottom)
    xc = c.w / 2
    xs = [xc - a / 2 * c.dpmm, xc + a / 2 * c.dpmm]
    ys = [c.origin + y0 * c.k, c.origin + (y0 + b) * c.k]
    yc = (ys[0] + ys[1]) / 2
    avoid = [(x, y, R + 0.5) for y in ys for x in xs]
    if dr.centre > 0:
        avoid.append((xc, yc, dr.centre / 2 + line + 0.5))
    c.dotted(xs[0], ys[0], xs[1], ys[0], avoid)
    c.dotted(xs[0], ys[1], xs[1], ys[1], avoid)
    c.dotted(xs[0], ys[0], xs[0], ys[1], avoid)
    c.dotted(xs[1], ys[0], xs[1], ys[1], avoid)
    c.dotted(xs[0], ys[0], xs[1], ys[1], avoid)
    c.dotted(xs[1], ys[0], xs[0], ys[1], avoid)
    for y in ys:
        for x in xs:
            c.mark(x, y, d)
    if dr.centre > 0:
        c.mark(xc, yc, dr.centre)
    else:
        c.cross(xc, yc, 2.0)
    _spacing_labels(c, xs, ys, R, a, b)


def _bolt_circle(c, dr):
    """bolts holes evenly round a circle of Ø pcd through their centres, the first on the centre line towards the
    start of the paper (half a step turned with `turn`), the circle dotted, centre lines dashed, the pcd below."""
    t, r, d, n = c.thick, c.r, dr.d, dr.bolts
    line = t / c.dpmm
    R = d / 2 + line
    rr = dr.pcd / 2
    yc_mm = rr + R + ARM + 1.0
    c.size(c.row(_layout("circle", dr, line)[1]) + c.bottom)
    xc, yc = c.w / 2, c.origin + yc_mm * c.k
    holes = []
    for i in range(n):
        a = (i + (0.5 if dr.turn else 0.0)) * 2 * math.pi / n
        holes.append((xc + math.sin(a) * rr * c.dpmm, yc - math.cos(a) * rr * c.k))
    c.hdash(yc, 0, c.w)
    c.vdash(xc, 0, c.h)
    avoid = [(x, y, R + 0.5) for x, y in holes]
    m = max(24, int(math.pi * dr.pcd / 1.5))
    for j in range(m):
        a = j * 2 * math.pi / m
        c.dot(xc + math.sin(a) * rr * c.dpmm, yc - math.cos(a) * rr * c.k, avoid)
    for x, y in holes:
        c.mark(x, y, d)
    if dr.centre > 0:
        c.mark(xc, yc, dr.centre)
    else:
        c.cross(xc, yc, 2.0)
    label = mm_text(dr.pcd)
    tw = c.text_width(label)
    c.text(label, _half_up(xc) + t + r(8) + tw // 2, c.row(yc_mm + rr + R + ARM + 1.0) + c.dh // 2)


def _hole_grid(c, dr):
    """cols × rows holes, step_x apart across and step_y along (centre to centre), centred across."""
    t, d = c.thick, dr.d
    R = d / 2 + t / c.dpmm
    y0 = R + ARM + 1.0
    c.size(c.row(_layout("holegrid", dr, t / c.dpmm)[1]) + c.bottom)
    xs = [c.w / 2 + (j - (dr.cols - 1) / 2) * dr.step_x * c.dpmm for j in range(dr.cols)]
    ys = [c.origin + (y0 + i * dr.step_y) * c.k for i in range(dr.rows)]
    for y in ys:
        for x in xs:
            c.mark(x, y, d)
    _spacing_labels(c, xs, ys, R, dr.step_x, dr.step_y)


def shape_rows(kind, width, dpi, length_mm=DEFAULT_MM, rect=DEFAULT_RECT, measured=DEFAULT_MEASURED,
               drill=DEFAULT_DRILL):
    """A measuring template or drilling guide (one of KINDS) as rows of 0/1 dots, `width` dots wide."""
    if kind == "ruler":
        return rows(width, dpi, length_mm, measured)
    c = _Sheet(width, dpi, measured)
    dr = drill.clamped()
    if kind in ("hole", "pair", "row"):
        _line_holes(c, dr, _line_count(kind, dr), _line_pitch(kind, dr))
        return c.rows()
    if kind in ("corners", "circle", "holegrid"):
        {"corners": _corners, "circle": _bolt_circle, "holegrid": _hole_grid}[kind](c, dr)
        return c.rows()
    if kind == "rectangle":
        _rectangle(c, *clamp_rect(rect[0], rect[1], width, dpi))
    elif kind == "grid":
        _grid(c, clamp_length(length_mm))
    elif kind == "holes":
        _circles(c, [(d, [mm_text(d)]) for d in gauge_sizes(dr)])
    elif kind == "rings":
        _circles(c, [(ring_diameter(us), ["US " + mm_text(us), "EU " + str(_half_up(math.pi * ring_diameter(us)))])
                     for us in RING_SIZES])
    elif kind == "protractor":
        _protractor(c, head_mm(width, dpi))
    else:
        raise ValueError(kind)
    return c.rows()


def shape_image(kind, width, dpi, length_mm=DEFAULT_MM, rect=DEFAULT_RECT, measured=DEFAULT_MEASURED,
                drill=DEFAULT_DRILL):
    """The template as a black-and-white PIL image ("L")."""
    rs = shape_rows(kind, width, dpi, length_mm, rect, measured, drill)
    img = Image.new("L", (width, len(rs)), 255)
    img.putdata([0 if v else 255 for row in rs for v in row])
    return img


def thumb_rows(kind, width, dpi):
    """What the Measurements gallery shows for a kind: it with THUMB_DRILL and short lengths; when that is still
    more than twice as long as wide (the ring sizer), only its start, as long as 1.25 widths."""
    rs = shape_rows(kind, width, dpi, 30, (36.0, 30.0), DEFAULT_MEASURED, THUMB_DRILL)
    return rs if len(rs) <= 2 * width else rs[:_half_up(width * 1.25)]
