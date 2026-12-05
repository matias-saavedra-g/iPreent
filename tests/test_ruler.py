"""Ruler: the same cases as android/app/src/test/java/com/ipreent/RulerTest.kt (keep them in step)."""
from ipreent import protocol, ruler


def summary(rows):
    """Height, black dots and a hash of where they are: the Kotlin port must give the same three numbers."""
    black, h = 0, 0
    for y, row in enumerate(rows):
        for x, v in enumerate(row):
            if v:
                black += 1
                h = (h * 31 + y * 1009 + x) % 1000000007
    return len(rows), black, h


def test_dots_per_mm():
    assert protocol.dots_per_mm(200) == 8.0                  # the vendor's "200 dpi" is 203.2 dpi
    assert round(protocol.dots_per_mm(300), 4) == 11.811
    assert protocol.paper_mm(800, 200) == 100.0


def test_ticks_are_rounded_one_by_one():
    lay = ruler.Layout(384, 200, 100)
    assert [lay.tick(mm) for mm in (0, 1, 10, 100)] == [58, 66, 138, 858]
    assert lay.height() == 924
    # Every mark within half a row of its exact place, however long the ruler: no error builds up.
    lay = ruler.Layout(384, 200, 1000, 98.5)
    for mm in range(0, 1001):
        exact = lay.origin + mm * lay.k
        assert abs(lay.tick(mm) - exact) <= 0.5


def test_feed_correction():
    # A printed 100 mm measured 98.5 mm: the paper moves 1.5 % less per row, so rows are spread out.
    lay = ruler.Layout(384, 200, 100, 98.5)
    assert [lay.tick(mm) for mm in (0, 1, 10, 100)] == [58, 66, 139, 870]
    assert lay.height() == 936


def test_limits():
    assert ruler.Layout(384, 200, 5).length == 10 and ruler.Layout(384, 200, 5000).length == 1000
    assert ruler.clamp_measured(50) == 90.0 and ruler.clamp_measured(150) == 110.0
    assert ruler.clamp_measured("x") == ruler.clamp_measured(float("nan")) == 100.0


def test_same_dots_as_android():
    assert summary(ruler.rows(384, 200, 100)) == (924, 35147, 602050560)
    assert summary(ruler.rows(384, 200, 25, 98.5)) == (327, 11727, 991820111)
    lay = ruler.Layout(576, 300, 50)                       # 300 dpi: sizes scale, still mm accurate
    assert (lay.thick, lay.origin, lay.tick(10), lay.tick(50)) == (3, 86, 204, 677)
    assert summary(ruler.rows(576, 300, 50)) == (774, 42189, 186042080)


def test_image_prints_exactly_the_rows():
    from ipreent import api
    rows, mode = api.rows_for([(ruler.image(384, 200, 20), True)], 384, dither=False)
    assert rows == ruler.rows(384, 200, 20) and mode == protocol.MODE_TEXT


# ---- Measuring templates (same cases in RulerTest.kt) ----------------------------------------------------------
def test_shapes_same_dots_as_android():
    s = ruler.shape_rows
    assert summary(s("rectangle", 384, 200, rect=(30, 50))) == (432, 3004, 534690550)
    assert summary(s("rectangle", 384, 200, rect=(48, 25.4), measured=98.5)) == (238, 2856, 318893795)
    assert summary(s("grid", 384, 200, 60)) == (514, 30410, 890772562)
    assert summary(s("holes", 384, 200)) == (1536, 14660, 761672650)
    assert summary(s("rings", 384, 200, measured=101.5)) == (2946, 31575, 641416291)
    assert summary(s("protractor", 384, 200)) == (722, 13732, 235183974)
    assert summary(s("protractor", 576, 300)) == (1067, 30578, 517015834)
    assert summary(s("holes", 576, 300)) == (2273, 32539, 488642942)
    assert s("ruler", 384, 200, 25, measured=98.5) == ruler.rows(384, 200, 25, 98.5)


def test_rectangle_is_the_size_asked():
    rows = ruler.shape_rows("rectangle", 384, 200, rect=(30, 50))
    black = [x for x, v in enumerate(rows[100]) if v]
    assert black[-1] + 1 - black[0] == 240                 # 30 mm × 8 dots per mm, outer edge to outer edge
    tall = [y for y, row in enumerate(rows) if row[black[0]]]
    assert tall[-1] + 1 - tall[0] == 400                   # 50 mm × 8 rows per mm
    # The feed correction stretches only the length along the paper.
    rows = ruler.shape_rows("rectangle", 384, 200, rect=(30, 50), measured=98.5)
    tall = [y for y, row in enumerate(rows) if row[black[0]]]
    assert tall[-1] + 1 - tall[0] == round(50 * 8 * 100 / 98.5)


def test_rectangle_limits():
    assert ruler.clamp_rect(100, 5000, 384, 200) == (48.0, 1000.0)       # the head is 48 mm wide
    assert ruler.clamp_rect(1, "x", 384, 200) == (ruler.MIN_SIDE, ruler.MIN_SIDE)
    assert ruler.clamp_rect(25.44, 60.06, 576, 300) == (25.4, 60.1)
    assert ruler.clamp_rect(99, 50, 576, 300)[0] == 48.7                  # 576 dots at 11.81 per mm
    assert ruler.mm_text(40.0) == "40" and ruler.mm_text(25.4) == "25.4" and ruler.mm_text(7.5) == "7.5"


def test_circles_are_the_size_asked():
    # The last hole is 24 mm: on its widest row the white inside the line is 24 mm (192 dots) across.
    def inside(row):
        xs = [x for x, v in enumerate(row) if v]
        if not xs:
            return 0
        a = next(x for x in xs if not row[x + 1])                     # end of the left line
        b = max(x for x in xs if not row[x - 1])                      # start of the right line
        return b - a - 1
    assert max(inside(row) for row in ruler.shape_rows("holes", 384, 200)[-300:]) == 192
    assert round(ruler.ring_diameter(7), 2) == 17.32                       # US 7, EU 54
    assert len(ruler.RING_SIZES) == 21 and ruler.RING_SIZES[-1] == 13


def test_every_kind_fits_any_head():
    for width, dpi in ((384, 200), (576, 300), (576, 200), (96, 200)):
        for kind in ruler.KINDS:
            rows = ruler.shape_rows(kind, width, dpi, 20)
            assert rows and all(len(r) == width for r in rows)


# ---- Drilling guides (same cases in RulerTest.kt) --------------------------------------------------------------
D = ruler.Drill


def test_drill_same_dots_as_android():
    s = ruler.shape_rows
    assert summary(s("hole", 384, 200)) == (148, 870, 856414196)
    assert summary(s("hole", 384, 200, drill=D(d=8, edge=20, start=15))) == (218, 2514, 676439280)
    assert summary(s("pair", 384, 200, drill=D(d=4, pair=30, mode="edges", edge=25))) == (404, 2574, 162945616)
    assert summary(s("pair", 384, 200, measured=98.5, drill=D(pair=128))) == (1189, 2390, 35364244)
    assert summary(s("row", 384, 200, drill=D(d=5, count=4, pitch=60, mode="span", start=10))) == (646, 3636, 134749612)
    assert summary(s("corners", 384, 200, drill=D(centre=10, across=36, along=36, mode="outside"))) == (388, 4644, 213328427)
    assert summary(s("circle", 384, 200)) == (468, 4942, 793133413)
    assert summary(s("circle", 576, 300, drill=D(bolts=5, centre=8, turn=True, pcd=32))) == (645, 10651, 472801178)
    assert summary(s("holegrid", 384, 200, drill=D(cols=4, rows=3, step_x=9.5, step_y=12))) == (340, 8064, 793615026)
    assert summary(s("holes", 384, 200, drill=D(gauge_from=10, gauge_to=3))) == (376, 5118, 601697043)


def centres(rows, y):
    """The middle of each run of black dots on row y (exact, in dots: a 2-dot bar from 167 to 168 is at 168.0)."""
    xs, run = [], []
    for x, v in enumerate(rows[y]):
        if v:
            run.append(x)
        elif run:
            xs.append((run[0] + run[-1] + 1) / 2)
            run = []
    return xs


def test_holes_are_where_asked():
    # Two holes 96 mm apart: their crosses are 96 × 8 = 768 rows apart, and the feed correction stretches that.
    rows = ruler.shape_rows("pair", 384, 200, drill=D(pair=96))
    col = [y for y, row in enumerate(rows) if all(row[x] for x in range(150, 160))]     # the horizontal arms
    arms = [y for y in col if y - 1 not in col]
    assert arms[1] - arms[0] == 768
    # Edges mode: a 30 mm gap between 4 mm holes is 34 mm between centres.
    assert ruler.spacing(30, "edges", 4, 2) == 34 and ruler.spacing(100, "outside", 10, 4) == 30
    assert ruler.spacing(90, "span", 5, 4) == 30
    # 20 mm from the side cut line: the cross's vertical bar is centred 20 × 8 = 160 dots right of the line's inner edge.
    rows = ruler.shape_rows("hole", 384, 200, drill=D(edge=20))
    line_edge = 8                                                                          # 1 mm
    y = 16 + 20                                                     # 2.5 mm down: the cross's arm above the circle
    bars = centres(rows, y)
    assert bars[0] == line_edge - 1 and line_edge + 160 in bars


def test_drill_check():
    c = ruler.drill_check
    assert c("pair", D(pair=5, d=6), 384, 200) == ("overlap",)
    assert c("row", D(count=4, pitch=10, mode="outside", d=6), 384, 200) == ("overlap",)
    assert c("circle", D(pcd=10, bolts=8, d=6), 384, 200) == ("overlap",)
    assert c("corners", D(across=10, along=10, centre=10, d=6), 384, 200) == ("overlap",)
    assert c("corners", D(across=50, along=10), 384, 200) == ("wide", 56.5, 48.0)
    assert c("corners", D(across=10, along=50), 384, 200) is None                 # the long side goes along
    assert c("hole", D(edge=45, d=6), 384, 200)[0] == "wide"
    assert c("row", D(count=50, pitch=100), 384, 200) == ("long",)
    assert c("holegrid", D(cols=4, step_x=12, d=6), 384, 200) is None
    assert ruler.gauge_sizes(D(gauge_from=6.2, gauge_to=6.3)) == [6.2]
    assert D(d=99, count=1, bolts=99, mode="x").clamped() == D(d=40.0, count=2, bolts=24)


def test_gallery_lists_every_kind_once():
    kinds = [k for _, ks in ruler.GALLERY for k in ks]
    assert sorted(kinds) == sorted(ruler.KINDS)
    for kind in ruler.KINDS:
        rows = ruler.thumb_rows(kind, 384, 200)
        assert 0 < len(rows) <= 2 * 384
