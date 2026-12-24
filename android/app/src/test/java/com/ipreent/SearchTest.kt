package com.ipreent

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Search.kt gives the same results as ipreent/search.py (shared cases: tests/search_cases.json, also used by tests/test_search.py). */
class SearchTest {
    private val file = File("src/main/assets/search/words.bin").readBytes()
    private val table = Search.Vectors(file)
    private val builtIn = File("src/main/assets/templates").listFiles { f -> f.name.endsWith(".svg") }!!.associateBy { it.name }
        .let { files -> Templates.fileOrder(files.keys).map { Templates.parse(files.getValue(it).readText(), Templates.idOf(it)) } }

    private fun index(items: List<Templates.Template>, vectors: Search.Vectors?) =
        Search.Index(items, vectors) { Templates.CATEGORIES.getValue(it) }

    private fun template(id: String, name: String, tags: String = "", category: String = "notes") =
        Templates.Template(id, name, category, 384.0, 100.0, null, emptyList(), "", tags = tags)

    /** A small words.bin with 2-number vectors. */
    private fun tiny(vararg words: Triple<String, Int, Pair<Int, Int>>): ByteArray {
        val list = words.joinToString("") { it.first + "\n" }.toByteArray()
        val b = ByteBuffer.allocate(16 + list.size + words.size * 3).order(ByteOrder.LITTLE_ENDIAN)
        b.put("IPW1".toByteArray()).putInt(words.size).putInt(2).putInt(list.size).put(list)
        words.forEach { b.put(it.second.toByte()) }
        words.forEach { b.put(it.third.first.toByte()).put(it.third.second.toByte()) }
        return b.array()
    }

    @Test fun sameResultsAsPython() {
        val queries = JSONObject(File("../../tests/search_cases.json").readText()).getJSONArray("queries")
        assertTrue(queries.length() > 0)
        val all = index(builtIn, table)
        for (i in 0 until queries.length()) {
            val case = queries.getJSONObject(i)
            val q = case.getString("q")
            val want = case.getJSONArray("hits")
            val got = all.search(q).take(10)
            assertEquals(q, (0 until want.length()).map { want.getJSONArray(it).getString(0) }, got.map { it.template.id })
            got.forEachIndexed { n, hit ->
                assertEquals("$q: ${hit.template.id}", want.getJSONArray(n).getDouble(1), hit.score, 1e-6)
                assertEquals("$q: ${hit.template.id}", want.getJSONArray(n).getBoolean(2), hit.similar)
            }
        }
    }

    @Test fun foldAndWords() {
        assertEquals("corazon", Search.fold("Corazón"))
        assertEquals("nino", Search.fold("NIÑO"))
        assertEquals(listOf("feliz", "cumpleanos", "2027"), Search.words("¡Feliz cumpleaños, 2027!"))
        assertEquals(emptyList<String>(), Search.words(" ... "))
    }

    @Test fun typos() {
        assertTrue(Search.typo("wedding", "weding", 1))
        assertTrue(Search.typo("wedding", "wedidng", 1))       // neighbours swapped: one mistake
        assertTrue(Search.typo("heart", "heart", 0))
        assertFalse(Search.typo("heart", "heat", 0))
        assertFalse(Search.typo("christmas", "chrstms", 1))
        assertTrue(Search.typo("christmas", "chrstms", 2))
        assertFalse(Search.typo("cat", "catalog", 2))
    }

    @Test fun lettersOfTwoWords() {
        assertEquals(Search.EXACT, Search.letters("cat", "cat"), 0.0)
        assertEquals(Search.PREFIX, Search.letters("ca", "cat"), 0.0)
        assertEquals(0.0, Search.letters("c", "cat"), 0.0)
        assertEquals(Search.LONGER, Search.letters("hearts", "heart"), 0.0)
        assertEquals(0.0, Search.letters("cats", "cat"), 0.0)   // too short to say "a longer form of it"
        assertEquals(Search.TYPO, Search.letters("haert", "heart"), 0.0)
        assertEquals(0.0, Search.letters("jeart", "heart"), 0.0) // the first letter must be right
        assertEquals(Search.TYPO, Search.letters("chrismtas", "christmas"), 0.0) // 8 letters or more: two mistakes allowed
    }

    @Test fun withoutTheTableLettersStillWork() {
        val items = index(listOf(template("cat-stamp", "Cat stamp", "gato kitten"), template("to-do", "To do")), null)
        assertEquals(listOf(Search.Hit(template("cat-stamp", "Cat stamp", "gato kitten"), 0.9, false)), items.search("the gato"))
        assertEquals(listOf("to-do"), items.search("TO DO").map { it.template.id })
        assertEquals(emptyList<Search.Hit>(), items.search("wedding"))
        assertEquals(emptyList<Search.Hit>(), items.search("  "))
        assertEquals(emptyList<Search.Hit>(), index(emptyList(), null).search("cat"))
    }

    @Test fun meaningFindsSimilarOnes() {
        val v = Search.Vectors(tiny(Triple("boda", 200, 100 to 0), Triple("car", 90, 0 to -127), Triple("wedding", 100, 127 to 0)))
        assertEquals(listOf(200, 90, 100, 120), listOf("boda", "car", "wedding", "bod").map(v::weight))
        val hits = index(listOf(template("a", "Car"), template("b", "Wedding")), v).search("boda")
        assertEquals(listOf("b"), hits.map { it.template.id })
        assertTrue(hits[0].similar)
        assertEquals(0.85, hits[0].score, 1e-9)
    }

    @Test fun everyWordOfTheTableIsFound() {
        val n = ByteBuffer.wrap(file).order(ByteOrder.LITTLE_ENDIAN).getInt(4)
        val length = ByteBuffer.wrap(file).order(ByteOrder.LITTLE_ENDIAN).getInt(12)
        val words = String(file, 16, length, Charsets.US_ASCII).trimEnd('\n').split("\n")
        assertEquals(n, words.size)
        words.forEachIndexed { i, w -> assertEquals(w, i, table.row(w)) }
        for (w in listOf("", "zzzzzz", "wedding2", "0")) assertEquals(w, -1, table.row(w))
    }

    @Test fun damagedFilesAreRefused() {
        val good = tiny(Triple("boda", 200, 100 to 0), Triple("car", 90, 0 to 127))
        Search.Vectors(good)
        val bad = listOf(ByteArray(0), ByteArray(16), good.copyOf(10), good.copyOf(good.size - 1), good + 0,
            good.copyOf().also { it[0] = 'X'.code.toByte() },
            good.copyOf().also { it[7] = -1 },                   // a huge number of words
            good.copyOf().also { it[20] = 'x'.code.toByte() })   // a line break missing in the word list
        for (b in bad) assertThrows(IllegalArgumentException::class.java) { Search.Vectors(b) }
    }
}
