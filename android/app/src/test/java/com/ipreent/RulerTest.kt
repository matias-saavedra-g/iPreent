package com.ipreent

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Same cases as tests/test_ruler.py: keep them in step. */
class RulerTest {
    /** Height, black dots and a hash of where they are: the Python twin must give the same three numbers. */
    private fun summary(rows: List<ByteArray>): Triple<Int, Int, Long> {
        var black = 0
        var h = 0L
        rows.forEachIndexed { y, row ->
            row.forEachIndexed { x, v ->
                if (v.toInt() != 0) { black++; h = (h * 31 + y * 1009 + x) % 1000000007L }
            }
        }
        return Triple(rows.size, black, h)
    }

    @Test fun dotsPerMm() {
        assertEquals(8.0, Protocol.dotsPerMm(200), 0.0)
        assertEquals(11.811, Protocol.dotsPerMm(300), 1e-3)
        assertEquals(100.0, Protocol.paperMm(800, 200), 0.0)
    }

    @Test fun ticksAreRoundedOneByOne() {
        val lay = Ruler.Layout(384, 200, 100)
        assertEquals(listOf(58, 66, 138, 858), listOf(0, 1, 10, 100).map { lay.tick(it) })
        assertEquals(924, lay.height())
        val long = Ruler.Layout(384, 200, 1000, 98.5)
        for (mm in 0..1000) assertTrue(Math.abs(long.tick(mm) - (long.origin + mm * long.k)) <= 0.5)
    }

    @Test fun feedCorrection() {
        val lay = Ruler.Layout(384, 200, 100, 98.5)
        assertEquals(listOf(58, 66, 139, 870), listOf(0, 1, 10, 100).map { lay.tick(it) })
        assertEquals(936, lay.height())
    }

    @Test fun limits() {
        assertEquals(10, Ruler.Layout(384, 200, 5).length)
        assertEquals(1000, Ruler.Layout(384, 200, 5000).length)
        assertEquals(90.0, Ruler.clampMeasured(50.0), 0.0)
        assertEquals(110.0, Ruler.clampMeasured(150.0), 0.0)
        assertEquals(100.0, Ruler.clampMeasured(Double.NaN), 0.0)
        assertEquals(100.0, Ruler.clampMeasured(null), 0.0)
    }

    @Test fun sameDotsAsPython() {
        assertEquals(Triple(924, 35147, 602050560L), summary(Ruler.rows(384, 200, 100)))
        assertEquals(Triple(327, 11727, 991820111L), summary(Ruler.rows(384, 200, 25, 98.5)))
        val lay = Ruler.Layout(576, 300, 50)
        assertEquals(listOf(3, 86, 204, 677), listOf(lay.thick, lay.origin, lay.tick(10), lay.tick(50)))
        assertEquals(Triple(774, 42189, 186042080L), summary(Ruler.rows(576, 300, 50)))
    }

    // ---- Measuring templates (same cases as tests/test_ruler.py) ----

    @Test fun shapesSameDotsAsPython() {
        fun s(kind: String, w: Int = 384, dpi: Int = 200, mm: Int = Ruler.DEFAULT_MM, rw: Double = Ruler.DEFAULT_RECT_W,
              rh: Double = Ruler.DEFAULT_RECT_H, m: Double = 100.0) = summary(Ruler.shapeRows(kind, w, dpi, mm, rw, rh, m))
        assertEquals(Triple(432, 3004, 534690550L), s("rectangle", rw = 30.0, rh = 50.0))
        assertEquals(Triple(238, 2856, 318893795L), s("rectangle", rw = 48.0, rh = 25.4, m = 98.5))
        assertEquals(Triple(514, 30410, 890772562L), s("grid", mm = 60))
        assertEquals(Triple(1536, 14660, 761672650L), s("holes"))
        assertEquals(Triple(2946, 31575, 641416291L), s("rings", m = 101.5))
        assertEquals(Triple(722, 13732, 235183974L), s("protractor"))
        assertEquals(Triple(1067, 30578, 517015834L), s("protractor", 576, 300))
        assertEquals(Triple(2273, 32539, 488642942L), s("holes", 576, 300))
        assertEquals(summary(Ruler.rows(384, 200, 25, 98.5)), s("ruler", mm = 25, m = 98.5))
    }

    @Test fun rectangleLimits() {
        assertEquals(Pair(48.0, 1000.0), Ruler.clampRect(100.0, 5000.0, 384, 200))
        assertEquals(Pair(Ruler.MIN_SIDE, Ruler.MIN_SIDE), Ruler.clampRect(1.0, null, 384, 200))
        assertEquals(Pair(25.4, 60.1), Ruler.clampRect(25.44, 60.06, 576, 300))
        assertEquals(48.7, Ruler.clampRect(99.0, 50.0, 576, 300).first, 0.0)
        assertEquals(listOf("40", "25.4", "7.5"), listOf(40.0, 25.4, 7.5).map(Ruler::mmText))
        assertEquals(17.32, Ruler.ringDiameter(7.0), 0.005)
        assertEquals(21, Ruler.RING_SIZES.size)
    }

    @Test fun everyKindFitsAnyHead() {
        for ((w, dpi) in listOf(384 to 200, 576 to 300, 576 to 200, 96 to 200))
            for (kind in Ruler.KINDS) {
                val rows = Ruler.shapeRows(kind, w, dpi, 20)
                assertTrue(rows.isNotEmpty() && rows.all { it.size == w })
            }
    }

    // ---- Drilling guides (same cases as tests/test_ruler.py) ----

    @Test fun drillSameDotsAsPython() {
        fun s(kind: String, dr: Ruler.Drill = Ruler.Drill(), w: Int = 384, dpi: Int = 200, m: Double = 100.0) =
            summary(Ruler.shapeRows(kind, w, dpi, measured = m, drill = dr))
        assertEquals(Triple(148, 870, 856414196L), s("hole"))
        assertEquals(Triple(218, 2514, 676439280L), s("hole", Ruler.Drill(d = 8.0, edge = 20.0, start = 15.0)))
        assertEquals(Triple(404, 2574, 162945616L), s("pair", Ruler.Drill(d = 4.0, pair = 30.0, mode = "edges", edge = 25.0)))
        assertEquals(Triple(1189, 2390, 35364244L), s("pair", Ruler.Drill(pair = 128.0), m = 98.5))
        assertEquals(Triple(646, 3636, 134749612L), s("row", Ruler.Drill(d = 5.0, count = 4, pitch = 60.0, mode = "span", start = 10.0)))
        assertEquals(Triple(388, 4644, 213328427L), s("corners", Ruler.Drill(centre = 10.0, across = 36.0, along = 36.0, mode = "outside")))
        assertEquals(Triple(468, 4942, 793133413L), s("circle"))
        assertEquals(Triple(645, 10651, 472801178L), s("circle", Ruler.Drill(bolts = 5, centre = 8.0, turn = true, pcd = 32.0), 576, 300))
        assertEquals(Triple(340, 8064, 793615026L), s("holegrid", Ruler.Drill(cols = 4, rows = 3, stepX = 9.5, stepY = 12.0)))
        assertEquals(Triple(376, 5118, 601697043L), s("holes", Ruler.Drill(gaugeFrom = 10.0, gaugeTo = 3.0)))
    }

    @Test fun drillCheck() {
        fun c(kind: String, dr: Ruler.Drill) = Ruler.drillCheck(kind, dr, 384, 200)
        assertEquals("overlap", c("pair", Ruler.Drill(pair = 5.0, d = 6.0))?.code)
        assertEquals("overlap", c("row", Ruler.Drill(count = 4, pitch = 10.0, mode = "outside", d = 6.0))?.code)
        assertEquals("overlap", c("circle", Ruler.Drill(pcd = 10.0, bolts = 8, d = 6.0))?.code)
        assertEquals("overlap", c("corners", Ruler.Drill(across = 10.0, along = 10.0, centre = 10.0, d = 6.0))?.code)
        assertEquals(Ruler.Problem("wide", 56.5, 48.0), c("corners", Ruler.Drill(across = 50.0, along = 10.0)))
        assertEquals(null, c("corners", Ruler.Drill(across = 10.0, along = 50.0)))
        assertEquals("wide", c("hole", Ruler.Drill(edge = 45.0, d = 6.0))?.code)
        assertEquals("long", c("row", Ruler.Drill(count = 50, pitch = 100.0))?.code)
        assertEquals(null, c("holegrid", Ruler.Drill(cols = 4, stepX = 12.0, d = 6.0)))
        assertEquals(listOf(6.2), Ruler.gaugeSizes(Ruler.Drill(gaugeFrom = 6.2, gaugeTo = 6.3)))
        assertEquals(Ruler.Drill(d = 40.0, count = 2, bolts = 24), Ruler.Drill(d = 99.0, count = 1, bolts = 99, mode = "x").clamped())
        assertEquals(34.0, Ruler.spacing(30.0, "edges", 4.0, 2), 0.0)
        assertEquals(30.0, Ruler.spacing(100.0, "outside", 10.0, 4), 0.0)
    }

    @Test fun galleryListsEveryKindOnce() {
        assertEquals(Ruler.KINDS.sorted(), Ruler.GALLERY.flatMap { it.second }.sorted())
        for (kind in Ruler.KINDS) assertTrue(Ruler.thumbRows(kind, 384, 200).size in 1..768)
    }
}
