package com.ipreent

import java.text.Normalizer
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Finds templates by what you mean, not only by their name: "wedding" finds the monograms, "gatito" the cat stamp.
 * Port of ipreent/search.py: same rules and same numbers (tests/search_cases.json checks both).
 *
 * Every typed word is matched by its letters (the same word, its beginning, a longer form, a typo) and by its
 * meaning (how close its vector is to those of the template's words, from assets/search/words.bin). A template's
 * words are its name, id, categories and `ip:tags`. Without words.bin the letters still work.
 *
 * No Android classes here, so it runs in plain JVM unit tests. [Index] never changes once made: use it from any thread.
 */
object Search {
    /** Little words that say nothing about a template. */
    private val STOP = ("a al an and con cuando de del el en for i in la las los mi mis my of para por que the to un una " +
        "when with y").split(" ").toSet()
    private const val NAME = 1.0             // how much a match counts, by where the word is
    private const val TAG = 0.9
    private const val CATEGORY = 0.7
    const val EXACT = 1.0
    const val PREFIX = 0.9
    const val LONGER = 0.8
    const val TYPO = 0.7
    private const val CLOSE = 0.45           // vectors less alike than this (cosine) have nothing to do with each other
    private const val ENOUGH = 0.3           // a template needs this score (0-1) to be shown
    private const val GOOD = 0.5             // ... and this one when others have the very words you typed
    private const val MAX_SIMILAR = 24
    private const val UNKNOWN_WEIGHT = 120   // for words not in the table: as much as an ordinary noun

    private val WORD = Regex("[a-z0-9]+")

    /** Lower case without accents: Corazón -> corazon, ñ -> n. */
    fun fold(s: String): String {
        val d = Normalizer.normalize(s.lowercase(), Normalizer.Form.NFD)
        val out = StringBuilder(d.length)
        var i = 0
        while (i < d.length) {
            val c = d.codePointAt(i)
            if (Character.getType(c) != Character.NON_SPACING_MARK.toInt()) out.appendCodePoint(c)
            i += Character.charCount(c)
        }
        return out.toString()
    }

    fun words(s: String): List<String> = WORD.findAll(fold(s)).map { it.value }.toList()

    /**
     * words.bin: word -> weight and vector (format in tools/build_search_words.py). The file stays one byte array and
     * words are found by binary search in it, which costs a cheap phone far less memory than a map of 38,000 strings.
     * Throws IllegalArgumentException if [bytes] isn't a whole word vector file.
     */
    class Vectors(private val bytes: ByteArray) {
        private val dim: Int
        private val starts: IntArray         // where each word starts; one more at the end
        private val weights: Int             // where the weights start
        private val vectors: Int             // where the vectors start

        init {
            require(bytes.size >= 16 && String(bytes, 0, 4, Charsets.ISO_8859_1) == "IPW1") { "not a word vector file" }
            val n = uint(4); val d = uint(8); val length = uint(12)
            val room = bytes.size - 16L
            // Each number is checked against the file's size first, so the products below can't overflow.
            require(n <= room && d <= room && length <= room && room == length + n * (1 + d)) { "not a word vector file" }
            dim = d.toInt()
            weights = 16 + length.toInt()
            vectors = weights + n.toInt()
            starts = IntArray(n.toInt() + 1)
            starts[0] = 16
            var found = 0
            for (i in 16 until weights) if (bytes[i] == NEWLINE) {
                require(found < n) { "damaged word list" }
                starts[++found] = i + 1
            }
            require(found.toLong() == n && starts[found] == weights) { "damaged word list" }
        }

        private fun uint(at: Int): Long = (0..3).fold(0L) { v, i -> v or ((bytes[at + i].toLong() and 0xff) shl (8 * i)) }

        /** The word's place in the table, or -1. */
        internal fun row(word: String): Int {
            var lo = 0
            var hi = starts.size - 2
            while (lo <= hi) {
                val mid = (lo + hi) ushr 1
                val c = compare(mid, word)
                if (c == 0) return mid
                if (c < 0) lo = mid + 1 else hi = mid - 1
            }
            return -1
        }

        private fun compare(row: Int, word: String): Int {
            val start = starts[row]
            val length = starts[row + 1] - 1 - start
            for (i in 0 until min(length, word.length)) {
                val c = (bytes[start + i].toInt() and 0xff) - word[i].code
                if (c != 0) return c
            }
            return length - word.length
        }

        fun weight(word: String): Int = row(word).let { if (it < 0) UNKNOWN_WEIGHT else bytes[weights + it].toInt() and 0xff }

        /** Sum of the products of two rows' numbers (a row with itself: the square of its length). */
        internal fun dot(a: Int, b: Int): Int {
            val i = vectors + a * dim
            val j = vectors + b * dim
            var sum = 0
            for (k in 0 until dim) sum += bytes[i + k] * bytes[j + k]
            return sum
        }

        private companion object { const val NEWLINE = '\n'.code.toByte() }
    }

    /** True if at most [most] letters were changed, added, missed or swapped with their neighbour. */
    fun typo(a: String, b: String, most: Int): Boolean {
        if (abs(a.length - b.length) > most) return false
        var before: IntArray? = null
        var prev = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            val cur = IntArray(b.length + 1)
            cur[0] = i
            for (j in 1..b.length) {
                var d = min(min(prev[j] + 1, cur[j - 1] + 1), prev[j - 1] + (if (a[i - 1] != b[j - 1]) 1 else 0))
                if (before != null && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1]) d = min(d, before[j - 2] + 1)
                cur[j] = d
            }
            before = prev
            prev = cur
        }
        return prev[b.length] <= most
    }

    /** How well a typed word matches a template's word by its letters (0 = not at all). */
    fun letters(q: String, w: String): Double = when {
        q == w -> EXACT
        q.length >= 2 && w.startsWith(q) -> PREFIX
        w.length >= 4 && q.startsWith(w) -> LONGER
        q.length >= 5 && q[0] == w[0] && typo(q, w, if (q.length >= 8) 2 else 1) -> TYPO
        else -> 0.0
    }

    /** [similar]: found by meaning, at least one typed word isn't in the template. */
    data class Hit(val template: Templates.Template, val score: Double, val similar: Boolean)

    /** One template's words: their places in the index's word list, and how much each counts. */
    private class Found(val words: IntArray, val values: DoubleArray)

    /** One typed word against every known word: matches by letters (or not), and the best of letters and meaning. */
    private class Match(val weight: Int, val byLetters: BooleanArray, val best: DoubleArray)

    /**
     * The words of some templates, ready to search. categoryName(key) gives a category's name for people.
     * Without [vectors] only the letters count.
     */
    class Index(items: List<Templates.Template>, private val vectors: Vectors?, categoryName: (String) -> String) {
        private val items = items.toList()
        private val all: Array<String>       // every word of every template, once
        private val found: List<Found>
        private val rows: IntArray           // each word's row in the table (-1 = not there)
        private val squares: IntArray

        init {
            val maps = this.items.map { t ->
                val m = LinkedHashMap<String, Double>()
                val cats = t.categories.joinToString(" ") { "$it ${categoryName(it)}" }
                for ((text, value) in listOf(cats to CATEGORY, t.tags to TAG, "${t.name} ${t.id}" to NAME))
                    for (w in words(text)) if (w.length > 1 && w !in STOP) m[w] = value
                m
            }
            all = maps.flatMapTo(sortedSetOf<String>()) { it.keys }.toTypedArray()
            val place = HashMap<String, Int>()
            all.forEachIndexed { i, w -> place[w] = i }
            found = maps.map { m -> Found(IntArray(m.size).also { a -> m.keys.forEachIndexed { i, w -> a[i] = place.getValue(w) } }, m.values.toDoubleArray()) }
            rows = IntArray(all.size) { vectors?.row(all[it]) ?: -1 }
            squares = IntArray(all.size) { if (rows[it] < 0) 0 else vectors!!.dot(rows[it], rows[it]) }
        }

        /** Hits for what was typed, best first: those with your words, then similar ones. Nothing typed: none. */
        fun search(query: String): List<Hit> {
            val every = words(query)
            val typed = every.filter { it !in STOP }.ifEmpty { every }
            if (typed.isEmpty()) return emptyList()
            val matches = typed.map(::match)
            val total = matches.sumOf { it.weight }
            val hits = mutableListOf<Hit>()
            items.forEachIndexed { n, t ->
                val f = found[n]
                var score = 0.0
                var similar = false
                for (m in matches) {
                    var top = 0.0
                    var mine = false
                    for (i in f.words.indices) {
                        val w = f.words[i]
                        top = max(top, f.values[i] * m.best[w])
                        mine = mine || m.byLetters[w]
                    }
                    score += m.weight * top
                    similar = similar || !mine
                }
                score /= total
                if (score >= ENOUGH) hits += Hit(t, score, similar)
            }
            // Stable: equal scores keep the gallery's order.
            val (close, exact) = hits.sortedWith(compareBy<Hit> { it.similar }.thenByDescending { it.score }).partition { it.similar }
            return exact + close.filter { it.score >= GOOD || exact.isEmpty() }.take(MAX_SIMILAR)
        }

        private fun match(q: String): Match {
            val row = vectors?.row(q) ?: -1
            val square = if (row < 0) 0 else vectors!!.dot(row, row)
            val byLetters = BooleanArray(all.size)
            val best = DoubleArray(all.size)
            for (i in all.indices) {
                val a = letters(q, all[i])
                var b = 0.0
                if (row >= 0 && rows[i] >= 0) {
                    val size = square.toLong() * squares[i]
                    val c = if (size != 0L) vectors!!.dot(row, rows[i]) / sqrt(size.toDouble()) else 0.0
                    if (c >= CLOSE) b = 0.34 + 0.51 * (c - CLOSE) / (1 - CLOSE)
                }
                byLetters[i] = a != 0.0
                best[i] = max(a, b)
            }
            return Match(vectors?.weight(q) ?: UNKNOWN_WEIGHT, byLetters, best)
        }
    }
}
