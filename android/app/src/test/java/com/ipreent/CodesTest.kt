package com.ipreent

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.GlobalHistogramBinarizer
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Codes.kt gives the same results as ipreent/codes.py (shared cases: tests/code_cases.json, also used by tests/test_codes.py). */
class CodesTest {
    init { Codes.load(File("src/main/assets/codes.json").readText()) }
    private val cases = JSONObject(File("../../tests/code_cases.json").readText())

    private fun rows(name: String) = cases.getJSONArray(name).let { a -> List(a.length()) { a.getJSONArray(it) } }.also { assertTrue(it.isNotEmpty()) }
    private fun JSONArray.map(i: Int) = getJSONObject(i).let { o -> o.keys().asSequence().associateWith { o.getString(it) } }

    @Test fun samePayloadsAsPython() {
        for (c in rows("payloads")) {
            val got = try { Codes.payload(c.getString(0), c.map(1)) } catch (e: Codes.CodeError) { "error: " + e.message }
            assertEquals(c.toString(), (c.get(2) as? JSONObject)?.let { "error: " + it.getString("error") } ?: c.getString(2), got)
        }
    }

    @Test fun sameDetailsBarsAndSizesAsPython() {
        for (c in rows("details")) assertEquals(c.toString(), c.getString(2), Codes.details(c.getString(0), c.map(1), "en"))
        for (c in rows("bars")) assertEquals(c.toString(), c.getString(2),
            Codes.bars(c.getString(0), Codes.prepare(c.getString(0), c.getString(1))).joinToString("") { if (it) "1" else "0" })
        for (c in rows("bar_layout")) {
            val got = try { Codes.barLayout(c.getString(0), c.getInt(1), c.getInt(2), c.getString(3), c.getBoolean(4)).let { "[${it.first},${it.second}]" } }
                catch (e: Codes.CodeError) { e.key }
            assertEquals(c.toString(), c.get(5).toString(), got)
        }
        for (c in rows("square_dots")) assertEquals(c.toString(), c.getInt(4), Codes.squareDots(c.getString(0), c.getInt(1), c.getInt(2), c.getString(3)))
    }

    /** The text ZXing's own reader finds in a square code drawn with 4 dots per square. */
    private fun read(rows: List<BooleanArray>, format: BarcodeFormat): String {
        val dots = 4; val edge = 8
        val w = (rows[0].size + 2 * edge) * dots; val h = (rows.size + 2 * edge) * dots
        val px = IntArray(w * h) { i -> if (rows.getOrNull(i / w / dots - edge)?.getOrNull(i % w / dots - edge) == true) 0 else 0xffffff }
        return MultiFormatReader().decode(BinaryBitmap(GlobalHistogramBinarizer(RGBLuminanceSource(w, h, px))),
            mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(format), DecodeHintType.TRY_HARDER to true)).text
    }

    @Test fun squareCodesCanBeReadBack() {
        for (text in listOf("HOLA-123", "Hola ñandú", "ñandú € 😀 日本", "ñandú € 日本", "Texto largo ñ ".repeat(12).trim())) {
            for (level in Codes.LEVELS) assertEquals(text, read(Codes.matrix("text", text, level), BarcodeFormat.QR_CODE))
            if (text.none { it.isSurrogate() }) assertEquals(text, read(Codes.matrix("datamatrix", text).also { assertEquals(it.size, it[0].size) }, BarcodeFormat.DATA_MATRIX))
            assertEquals(text, read(Codes.matrix("aztec", text), BarcodeFormat.AZTEC))
            val wide = Codes.matrixFor("pdf417", text, "M", 384)
            assertTrue("${wide[0].size} wide", 384 / (wide[0].size + 4) >= 2)
            assertEquals(text, read(wide, BarcodeFormat.PDF_417))
        }
    }

    @Test fun tooMuchTextIsAnError() {
        for (id in listOf("text", "datamatrix", "pdf417", "aztec"))
            assertEquals(id, "long", try { Codes.matrix(id, "x".repeat(6000)); "" } catch (e: Codes.CodeError) { e.key })
    }

    @Test fun textsFollowTheLanguage() {
        val e = try { Codes.payload("wifi", emptyMap()); null } catch (e: Codes.CodeError) { e }!!
        assertEquals("Nombre de la red: falta llenarlo", e.text("es"))
        assertEquals("Network name: fill this in", e.text("fr"))
        assertEquals(28, Codes.kinds().size)
        assertFalse("JBSW" in Codes.details("otp", mapOf("secret" to "JBSWY3DPEHPK3PXP", "issuer" to "a", "account" to "b"), "en"))
    }
}
