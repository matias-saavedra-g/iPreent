package com.ipreent

/**
 * A millimetre ruler printed along the paper, for measuring things and for timing the printer on video.
 * Line-by-line port of ipreent/ruler.py (read its docstring for the accuracy notes): plain geometry with
 * seven-segment digits and no fonts, so the phone prints exactly the same dots as the PC. RulerTest.kt and
 * tests/test_ruler.py check the same numbers.
 */
object Ruler {
    const val DEFAULT_MM = 100
    const val MIN_MM = 10
    const val MAX_MM = 1000
    const val DEFAULT_MEASURED = 100.0     // what a printed 100 mm measured: 100 = no correction
    const val MIN_MEASURED = 90.0
    const val MAX_MEASURED = 110.0

    /** Seven segments: a top, b top right, c bottom right, d bottom, e bottom left, f top left, g middle. */
    private val SEGMENTS = listOf("abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcdfg")

    private fun halfUp(v: Double): Int = Math.floor(v + 0.5).toInt()

    fun clampLength(mm: Int) = mm.coerceIn(MIN_MM, MAX_MM)

    fun clampMeasured(v: Double?): Double =
        if (v == null || v.isNaN()) DEFAULT_MEASURED else v.coerceIn(MIN_MEASURED, MAX_MEASURED)

    /** Paper rows per real millimetre, after the feed correction. */
    fun rowsPerMm(dpi: Int, measured: Double = DEFAULT_MEASURED) = Protocol.dotsPerMm(dpi) * 100.0 / clampMeasured(measured)

    private class Canvas(val w: Int, val h: Int) {
        val px = List(h) { ByteArray(w) }

        /** Black rectangle [x0, x1) × [y0, y1), clipped to the canvas. */
        fun fill(x0: Int, y0: Int, x1: Int, y1: Int) {
            val a = maxOf(0, x0); val b = minOf(w, x1)
            for (y in maxOf(0, y0) until minOf(h, y1)) if (b > a) px[y].fill(1, a, b)
        }

        fun digit(d: Int, x: Int, y: Int, w: Int, h: Int, s: Int) {
            val segs = SEGMENTS[d]
            val mid = y + (h - s) / 2
            val half = y + h / 2
            if ('a' in segs) fill(x, y, x + w, y + s)
            if ('d' in segs) fill(x, y + h - s, x + w, y + h)
            if ('g' in segs) fill(x, mid, x + w, mid + s)
            if ('f' in segs) fill(x, y, x + s, half + s / 2)
            if ('b' in segs) fill(x + w - s, y, x + w, half + s / 2)
            if ('e' in segs) fill(x, half - s / 2, x + s, y + h)
            if ('c' in segs) fill(x + w - s, half - s / 2, x + w, y + h)
        }

        /** n centred on (cx, cy). */
        fun number(n: Int, cx: Int, cy: Int, w: Int, h: Int, s: Int, gap: Int) {
            val text = n.toString()
            val total = text.length * w + (text.length - 1) * gap
            val x = cx - total / 2
            text.forEachIndexed { i, ch -> digit(ch - '0', x + i * (w + gap), cy - h / 2, w, h, s) }
        }
    }

    /** Where everything goes, in dots and rows; sizes scale so they stay the same in mm on 300 dpi printers. */
    class Layout(val width: Int, dpi: Int, lengthMm: Int = DEFAULT_MM, measured: Double = DEFAULT_MEASURED) {
        val dpmm = Protocol.dotsPerMm(dpi)
        val length = clampLength(lengthMm)
        val k = rowsPerMm(dpi, measured)
        private val s = dpmm / 8.0
        fun r(v: Int) = maxOf(1, halfUp(v * s))
        val thick = r(2)                          // every tick and line is 2 dots (1/4 mm) thick
        val top = r(8)                            // the scale across the paper starts here
        val origin = top + thick + r(48)          // row of the 0 mm line of the ruler along the paper
        val bottom = r(64)                        // room for the last number, under the end line

        /** Top row of the tick at [mm] along the paper (each one rounded on its own). */
        fun tick(mm: Int) = origin + halfUp(mm * k)

        fun height() = tick(length) + thick + bottom
    }

    /** The ruler as rows of 0/1 dots (1 = black), [width] dots wide. */
    fun rows(width: Int, dpi: Int, lengthMm: Int = DEFAULT_MM, measured: Double = DEFAULT_MEASURED): List<ByteArray> {
        val lay = Layout(width, dpi, lengthMm, measured)
        val t = lay.thick
        val w = width
        val c = Canvas(w, lay.height())
        fun r(v: Int) = lay.r(v)

        // Across the paper: a baseline with a tick every mm (longer every 5 and 10), numbered in cm.
        val y = lay.top
        c.fill(0, y, w, y + t)
        var mm = 0
        while (true) {
            var x = halfUp(mm * lay.dpmm)
            if (x > w - 1) break
            x = minOf(x, w - t)
            val long = if (mm % 10 == 0) r(32) else if (mm % 5 == 0) r(20) else r(12)
            c.fill(x, y + t, x + t, y + t + long)
            if (mm % 10 == 0 && x + r(4) + r(10) <= w) c.digit(mm / 10 % 10, x + r(4), y + t + r(14), r(10), r(16), r(2))
            mm++
        }

        // Along the paper: ticks on both edges, a full line at 0 and at the end, numbers every cm,
        // a dashed guide across at every cm and the timing track (blocks switching every mm).
        val short = r(24); val mid = r(40); val long = r(64)
        val t0 = r(72); val t1 = r(88)
        val dw = r(26); val dh = r(44); val ds = r(5); val gap = r(8)
        for (m in 0..lay.length) {
            val p = lay.tick(m)
            if (m == 0 || m == lay.length) c.fill(0, p, w, p + t)
            else {
                val n = if (m % 10 == 0) long else if (m % 5 == 0) mid else short
                c.fill(0, p, n, p + t)
                c.fill(w - n, p, w, p + t)
            }
            if (m < lay.length && m % 2 == 0) {
                val q = lay.tick(m + 1)
                c.fill(t0, p, t1, q)
                c.fill(w - t1, p, w - t0, q)
            }
            if (m % 10 == 0) {                    // the number sits just under its tick, like a tape measure
                c.number(m / 10, w / 2, p + t + r(6) + dh / 2, dw, dh, ds, gap)
                if (m in 1 until lay.length) {
                    val x0 = t1 + r(8); val x1 = w - t1 - r(8)
                    var x = x0
                    while (x < x1) { c.fill(x, p, minOf(x + r(4), x1), p + 1); x += r(8) }
                }
            }
        }
        return c.px
    }

    // ---- Measuring templates: rectangle, grid, hole gauge, ring sizer, protractor (port of ruler.py) ----------
    // Plain geometry like the ruler; only + - * / sqrt on doubles (rounded the same by IEEE in both languages), so
    // the phone prints the same dots as the PC. Keep it line by line in step with ruler.py.

    val KINDS = listOf("ruler", "rectangle", "grid", "holes", "rings", "protractor")
    const val MIN_SIDE = 5.0
    const val DEFAULT_RECT_W = 40.0
    const val DEFAULT_RECT_H = 60.0
    /** Hole & bolt gauge: drill bits and metric bolts (M3 = 3 mm), diameter in mm. */
    val HOLES = listOf(1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0,
        14.0, 16.0, 18.0, 20.0, 22.0, 24.0)
    /** Ring sizer: US 3 to 13 in half sizes; inner diameter = 11.63 + 0.8128 × US mm, EU = circumference in mm. */
    val RING_SIZES = List(21) { 3 + it / 2.0 }
    private val GLYPHS = SEGMENTS.withIndex().associate { ('0' + it.index) to it.value } +
        mapOf('U' to "bcdef", 'S' to "afgcd", 'E' to "adefg")

    fun ringDiameter(us: Double) = 11.63 + 0.8128 * us

    /** How wide the print head prints, in mm. */
    fun headMm(width: Int, dpi: Int) = width / Protocol.dotsPerMm(dpi)

    /** A side in mm, to 0.1 mm, between MIN_SIDE and [hi]. */
    fun clampSide(v: Double?, hi: Double): Double {
        var x = if (v == null || v.isNaN()) MIN_SIDE else v
        x = halfUp(minOf(maxOf(x, 0.0), 10000.0) * 10) / 10.0
        return minOf(maxOf(x, MIN_SIDE), Math.floor(hi * 10) / 10)
    }

    /** Width across (up to the print head) and length along the paper (up to MAX_MM). */
    fun clampRect(w: Double?, h: Double?, width: Int, dpi: Int) =
        Pair(clampSide(w, headMm(width, dpi)), clampSide(h, MAX_MM.toDouble()))

    /** 25.4 → "25.4", 40.0 → "40". */
    fun mmText(v: Double): String {
        val t = halfUp(v * 10)
        return (t / 10).toString() + if (t % 10 == 0) "" else "." + (t % 10)
    }

    /** A canvas that knows millimetres: x = dots across, y = rows along the paper from [origin]. */
    private class Sheet(val w: Int, dpi: Int, measured: Double) {
        val dpmm = Protocol.dotsPerMm(dpi)
        val k = rowsPerMm(dpi, measured)
        private val s = dpmm / 8.0
        fun r(v: Int) = maxOf(1, halfUp(v * s))
        val thick = r(2)
        val origin = r(16)
        val bottom = r(16)
        val dw = r(10); val dh = r(16); val ds = r(2); val gap = r(4)
        var h = 0
        var px: List<ByteArray> = emptyList()

        fun size(height: Int) { h = height; px = List(height) { ByteArray(w) } }
        fun row(mm: Double) = origin + halfUp(mm * k)
        fun col(mm: Double) = halfUp(mm * dpmm)

        fun fill(x0: Int, y0: Int, x1: Int, y1: Int) {
            val a = maxOf(0, x0); val b = minOf(w, x1)
            for (y in maxOf(0, y0) until minOf(h, y1)) if (b > a) px[y].fill(1, a, b)
        }

        fun clear(x0: Int, y0: Int, x1: Int, y1: Int) {
            val a = maxOf(0, x0); val b = minOf(w, x1)
            for (y in maxOf(0, y0) until minOf(h, y1)) if (b > a) px[y].fill(0, a, b)
        }

        fun textWidth(text: String) =
            text.sumOf { if (it == '.') ds else if (it == ' ') dw / 2 else dw } + (text.length - 1) * gap

        /** Small seven-segment text (digits, '.', ' ', U, S, E) centred on (cx, cy). */
        fun text(text: String, cx: Int, cy: Int) {
            var x = cx - textWidth(text) / 2
            val y = cy - dh / 2
            for (ch in text) {
                when (ch) {
                    '.' -> { fill(x, y + dh - ds, x + ds, y + dh); x += ds + gap }
                    ' ' -> x += dw / 2 + gap
                    else -> { glyph(GLYPHS.getValue(ch), x, y, dw, dh, ds); x += dw + gap }
                }
            }
        }

        fun glyph(segs: String, x: Int, y: Int, w: Int, h: Int, s: Int) {
            val mid = y + (h - s) / 2
            val half = y + h / 2
            if ('a' in segs) fill(x, y, x + w, y + s)
            if ('d' in segs) fill(x, y + h - s, x + w, y + h)
            if ('g' in segs) fill(x, mid, x + w, mid + s)
            if ('f' in segs) fill(x, y, x + s, half + s / 2)
            if ('b' in segs) fill(x + w - s, y, x + w, half + s / 2)
            if ('e' in segs) fill(x, half - s / 2, x + s, y + h)
            if ('c' in segs) fill(x + w - s, half - s / 2, x + w, y + h)
        }

        /** Black where a ≤ distance ≤ b mm from (cx dots, cy rows), measured in mm; only x ≥ cx if [rightOnly]. */
        fun ring(cx: Double, cy: Double, a: Double, b: Double, rightOnly: Boolean = false) {
            for (y in maxOf(0, Math.floor(cy - b * k).toInt() - 1) until minOf(h, Math.ceil(cy + b * k).toInt() + 2)) {
                val dy = (y + 0.5 - cy) / k
                if (dy * dy > b * b) continue
                val hb = Math.sqrt(b * b - dy * dy) * dpmm
                var x0 = maxOf(0, Math.ceil(cx - hb - 0.5).toInt())
                val x1 = minOf(w - 1, Math.floor(cx + hb - 0.5).toInt())
                if (rightOnly) x0 = maxOf(x0, Math.ceil(cx - 0.5).toInt())
                val ha = if (dy * dy < a * a) Math.sqrt(a * a - dy * dy) * dpmm else -1.0
                val p = px[y]
                for (x in x0..x1) if (ha < 0 || Math.abs(x + 0.5 - cx) >= ha) p[x] = 1
            }
        }

        /** A line along the unit vector (ux, uy) from r0 to r1 mm away from (cx, cy), [thick] dots wide. */
        fun ray(cx: Double, cy: Double, ux: Double, uy: Double, r0: Double, r1: Double) {
            val half = thick / 2.0 / dpmm
            val xa = cx + r0 * ux * dpmm; val xb = cx + r1 * ux * dpmm
            val ya = cy + r0 * uy * k; val yb = cy + r1 * uy * k
            for (y in maxOf(0, Math.floor(minOf(ya, yb)).toInt() - thick) until minOf(h, Math.ceil(maxOf(ya, yb)).toInt() + thick)) {
                val dy = (y + 0.5 - cy) / k
                val p = px[y]
                for (x in maxOf(0, Math.floor(minOf(xa, xb)).toInt() - thick) until minOf(w, Math.ceil(maxOf(xa, xb)).toInt() + thick)) {
                    val dx = (x + 0.5 - cx) / dpmm
                    val along = dx * ux + dy * uy
                    if (along in r0..r1 && Math.abs(dx * uy - dy * ux) <= half) p[x] = 1
                }
            }
        }
    }

    /** An outline whose outer edges are wMm across and hMm along, centred, with a centre cross and its sizes. */
    private fun rectangle(c: Sheet, wMm: Double, hMm: Double) {
        val t = c.thick
        val wd = c.col(wMm)
        val x0 = Math.floorDiv(c.w - wd, 2)
        val x1 = x0 + wd
        val y0 = c.row(0.0); val y1 = c.row(hMm)
        c.size(y1 + c.bottom)
        c.fill(x0, y0, x1, y0 + t)
        c.fill(x0, y1 - t, x1, y1)
        c.fill(x0, y0, x0 + t, y1)
        c.fill(x1 - t, y0, x1, y1)
        val cx = (x0 + x1) / 2; val cy = (y0 + y1) / 2; val arm = c.r(16)
        c.fill(cx - arm, cy - t / 2, cx + arm, cy - t / 2 + t)
        c.fill(cx - t / 2, cy - arm, cx - t / 2 + t, cy + arm)
        val in0 = x0 + t + c.r(4); val in1 = x1 - t - c.r(4)
        val top = y0 + t + c.r(4)
        var label = mmText(wMm)
        if (c.textWidth(label) <= in1 - in0 && top + c.dh <= cy - arm - c.r(4)) c.text(label, cx, top + c.dh / 2)
        label = mmText(hMm)
        val lw = c.textWidth(label)
        if (in0 + lw <= cx - arm - c.r(4) && top + c.dh + c.r(4) <= cy - c.dh / 2) c.text(label, in0 + lw / 2, cy)
    }

    /** 1 mm grid (dotted), solid every 5 mm, thick every 10 mm, centimetres numbered along the left edge. */
    private fun grid(c: Sheet, length: Int) {
        val t = c.thick; val w = c.w
        val y0 = c.row(0.0); val y1 = c.row(length.toDouble())
        c.size(y1 + t + c.bottom)
        var mm = 0
        while (true) {
            var x = c.col(mm.toDouble())
            if (x > w - 1) break
            val th = if (mm % 10 == 0) t else 1
            x = minOf(x, w - th)
            for (y in y0 until y1 + t) if (mm % 5 == 0 || (y - y0) % 2 == 0) c.px[y].fill(1, x, x + th)
            mm++
        }
        for (m in 0..length) {
            val p = c.row(m.toDouble())
            val th = if (m % 10 == 0) t else 1
            if (m % 5 == 0) c.fill(0, p, w, p + th)
            else { val row = c.px[p]; for (x in 0 until w step 2) row[x] = 1 }
        }
        for (m in 10 until length step 10) {
            val p = c.row(m.toDouble()) + t
            val label = (m / 10).toString()
            val x0 = c.col(1.0) + 1
            c.clear(x0, p, x0 + c.textWidth(label) + 2 * c.r(2), p + c.dh + 2 * c.r(2))
            c.text(label, x0 + c.r(2) + c.textWidth(label) / 2, p + c.r(2) + c.dh / 2)
        }
    }

    private class Cell(val d: Double, val labels: List<String>, val cw: Int)

    /** Circles laid out in rows across the paper. The inner edge of each circle's line is the diameter, so a bolt,
     *  drill bit or ring of that size just covers the white inside. */
    private fun circles(c: Sheet, items: List<Pair<Double, List<String>>>) {
        val t = c.thick
        val margin = c.r(16); val space = c.r(24)
        val lineMm = t / c.dpmm
        val cells = items.map { (d, labels) -> Cell(d, labels, maxOf(c.col(d) + 2 * t, labels.maxOf { c.textWidth(it) })) }
        val rows = mutableListOf<List<Cell>>()
        var cur = mutableListOf<Cell>()
        var used = 0
        for (cell in cells) {
            var need = if (cur.isEmpty()) cell.cw else used + space + cell.cw
            if (cur.isNotEmpty() && need > c.w - 2 * margin) { rows.add(cur); cur = mutableListOf(); need = cell.cw }
            cur.add(cell)
            used = need
        }
        if (cur.isNotEmpty()) rows.add(cur)
        var y = 0.0
        val plan = mutableListOf<Triple<List<Cell>, Double, Double>>()
        for (row in rows) {
            val dmax = row.maxOf { it.d } + 2 * lineMm
            val nlab = row.maxOf { it.labels.size }
            plan.add(Triple(row, y, dmax))
            y += dmax + 1.0 + nlab * (c.dh / c.k + 1.0) + 2.0
        }
        c.size(c.row(y) + c.bottom)
        for ((row, top, dmax) in plan) {
            val total = row.sumOf { it.cw } + space * (row.size - 1)
            var x = Math.floorDiv(c.w - total, 2)
            val cy = c.origin + (top + dmax / 2) * c.k
            for (cell in row) {
                val cx = x + cell.cw / 2.0
                c.ring(cx, cy, cell.d / 2, cell.d / 2 + lineMm)
                var ly = c.row(top + dmax + 1.0)
                for (s in cell.labels) {
                    c.text(s, cx.toInt(), ly + c.dh / 2)
                    ly += c.dh + halfUp(1.0 * c.k)
                }
                x += cell.cw + space
            }
        }
    }

    /** A half protractor: centre 3 mm from the left edge, baseline along the paper, 0° towards the start, a tick
     *  every degree (longer every 5 and 10), numbered every 10°. */
    private fun protractor(c: Sheet, head: Double) {
        val t = c.thick
        val rad = Math.floor(head - 5).toInt()
        val cx = c.col(3.0)
        val cy = c.row(rad.toDouble())
        c.size(c.row(2.0 * rad) + t + c.bottom)
        c.fill(cx - t / 2, c.row(0.0) - c.r(8), cx - t / 2 + t, c.row(2.0 * rad) + c.r(8))
        c.ring(cx.toDouble(), cy.toDouble(), rad - t / c.dpmm, rad.toDouble(), rightOnly = true)
        for (deg in 0..180) {
            val a = deg * Math.PI / 180
            val ux = Math.sin(a); val uy = -Math.cos(a)
            val n = if (deg % 10 == 0) 5.0 else if (deg % 5 == 0) 3.5 else 2.0
            c.ray(cx.toDouble(), cy.toDouble(), ux, uy, rad - n, rad.toDouble())
            if (deg == 90) c.ray(cx.toDouble(), cy.toDouble(), ux, uy, 0.0, rad.toDouble())
            if (deg % 10 == 0) {
                val label = deg.toString()
                val at = if (deg == 0 || deg == 180) rad - 5.0 else rad - 9.0
                var lx = halfUp(cx + at * ux * c.dpmm)
                var ly = halfUp(cy + at * uy * c.k)
                lx = maxOf(lx, cx + t + c.r(4) + c.textWidth(label) / 2)
                if (deg == 90) ly -= c.dh / 2 + t + c.r(4)
                c.text(label, lx, ly)
            }
        }
    }

    /** A measuring template (one of [KINDS]) as rows of 0/1 dots, [width] dots wide. */
    fun shapeRows(kind: String, width: Int, dpi: Int, lengthMm: Int = DEFAULT_MM, rectW: Double = DEFAULT_RECT_W,
                  rectH: Double = DEFAULT_RECT_H, measured: Double = DEFAULT_MEASURED): List<ByteArray> {
        if (kind == "ruler") return rows(width, dpi, lengthMm, measured)
        val c = Sheet(width, dpi, measured)
        when (kind) {
            "rectangle" -> { val (w, h) = clampRect(rectW, rectH, width, dpi); rectangle(c, w, h) }
            "grid" -> grid(c, clampLength(lengthMm))
            "holes" -> circles(c, HOLES.map { it to listOf(mmText(it)) })
            "rings" -> circles(c, RING_SIZES.map { us ->
                ringDiameter(us) to listOf("US " + mmText(us), "EU " + halfUp(Math.PI * ringDiameter(us)))
            })
            "protractor" -> protractor(c, headMm(width, dpi))
            else -> throw IllegalArgumentException(kind)
        }
        return c.px
    }
}
