package com.ipreent

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.MultiFormatWriter
import com.google.zxing.WriterException
import com.google.zxing.datamatrix.encoder.SymbolShapeHint
import com.google.zxing.pdf417.encoder.Compaction
import com.google.zxing.pdf417.encoder.Dimensions
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel
import com.google.zxing.qrcode.encoder.Encoder
import org.json.JSONObject
import java.math.BigInteger
import java.time.DateTimeException
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * QR codes and barcodes: what they can hold (Wi-Fi, contact, EAN-13...), checked and drawn for thermal paper.
 * Port of ipreent/codes.py (same functions, same shared cases in tests/code_cases.json). The kinds, their fields and
 * all their texts come from assets/codes.json, a copy of ipreent/codes.json. Pure Kotlin; [CodeArt] draws.
 */
object Codes {
    val SIZES = listOf("small", "medium", "large")
    val LEVELS = listOf("L", "M", "Q", "H")      // QR error correction: 7, 15, 25, 30 % of the code may be damaged
    const val FNC1 = '\u00f1'                    // Code 128's "GS1 data follows" / end-of-field sign, inside [prepare]d data
    const val MAX_LINES = 2400                   // longest barcode along the paper (30 cm)
    private val YES = setOf("yes", "true", "1", "on", "si", "sí")

    /** A text in every language it exists in; English when there is no other. */
    class Text(private val byLang: Map<String, String>) {
        operator fun get(lang: String) = byLang[lang]?.ifEmpty { null } ?: byLang.getValue("en")
    }

    /** [type]: text, lines, digits, number, url, email, phone, secret, date, choice, check. */
    class Field(val key: String, val type: String, val required: Boolean, private val unless: Pair<String, String>?,
                val label: Text, val hint: Text?, val choices: List<Pair<String, Text>>) {
        /** False for a field another one makes pointless (the password of an open network). */
        fun shown(values: Map<String, String>) = unless == null || values[unless.first] != unless.second
    }

    /** [group]: `qr` (contents of a QR code) or `bar` (other codes). */
    class Kind(val id: String, val group: String, val square: Boolean, val name: Text, val help: Text, val fields: List<Field>) {
        fun field(key: String) = fields.first { it.key == key }
    }

    /** The fields can't make a code: [text] says why. */
    class CodeError(val key: String, vararg val args: Any) : IllegalArgumentException() {
        fun text(lang: String) = Codes.text(key, lang, *args.map { if (it is Field) it.label[lang] else it }.toTypedArray())
        override val message get() = text("en")
    }

    private lateinit var kindsById: Map<String, Kind>
    private lateinit var texts: Map<String, Text>

    @Synchronized fun init(ctx: Context) {
        if (!::kindsById.isInitialized) load(ctx.assets.open("codes.json").use { it.readBytes().toString(Charsets.UTF_8) })
    }

    fun load(json: String) {
        fun text(o: JSONObject) = Text(o.keys().asSequence().associateWith { o.getString(it) })
        val root = JSONObject(json)
        texts = root.getJSONObject("texts").let { t -> t.keys().asSequence().associateWith { text(t.getJSONObject(it)) } }
        val list = root.getJSONArray("kinds")
        kindsById = (0 until list.length()).map { list.getJSONObject(it) }.associate { k ->
            val fields = k.getJSONArray("fields")
            k.getString("id") to Kind(k.getString("id"), k.getString("group"),
                k.getString("group") == "qr" || k.optBoolean("square"), text(k.getJSONObject("name")), text(k.getJSONObject("help")),
                (0 until fields.length()).map { fields.getJSONObject(it) }.map { f ->
                    val choices = f.optJSONArray("choices")
                    Field(f.getString("key"), f.getString("type"), f.optBoolean("required"),
                        f.optJSONArray("unless")?.let { it.getString(0) to it.getString(1) },
                        text(f.getJSONObject("label")), f.optJSONObject("hint")?.let(::text),
                        (0 until (choices?.length() ?: 0)).map { choices!!.getJSONObject(it) }
                            .map { it.getString("id") to text(it.getJSONObject("name")) })
                })
        }
    }

    fun kinds(group: String? = null) = kindsById.values.filter { group == null || it.group == group }
    fun kind(id: String) = kindsById.getValue(id)

    fun text(key: String, lang: String, vararg args: Any): String =
        args.foldIndexed(texts.getValue(key)[lang]) { i, s, a -> s.replace("{$i}", a.toString()) }

    // ---- what goes inside a QR code ----

    private fun err(key: String, vararg args: Any): Nothing = throw CodeError(key, *args)
    private fun String.squeeze(also: String = "") = filterNot { it.isWhitespace() || it in also }

    /** The values by key: spaces round them removed (not in secrets), hidden fields dropped, required ones there. */
    private fun clean(k: Kind, values: Map<String, String>): Map<String, String> {
        val out = LinkedHashMap<String, String>()
        for (f in k.fields) {
            val v = values[f.key].orEmpty().replace("\r\n", "\n")
            out[f.key] = when {
                f.type == "check" -> if (v.trim().lowercase(Locale.ROOT) in YES) "yes" else ""
                f.type == "choice" -> v.trim().lowercase(Locale.ROOT).ifEmpty { f.choices[0].first }.also { c ->
                    if (f.choices.none { it.first == c }) err("choice", f, f.choices.joinToString(", ") { it.first })
                }
                f.type == "secret" || f.key == "ssid" -> v
                else -> v.trim()
            }
        }
        for (f in k.fields) {
            if (!f.shown(out)) out[f.key] = "" else if (f.required && out.getValue(f.key).isBlank()) err("need", f)
        }
        return out
    }

    private fun esc(s: String, chars: String) = buildString { for (c in s) { if (c in chars) append('\\'); append(c) } }

    /** Text inside a vCard or calendar event (RFC 6350, RFC 5545). */
    private fun card(s: String) = esc(s, "\\;,").replace("\n", "\\n")

    /** Percent-encoded for a link: everything but letters, digits and - . _ ~ */
    private fun url(s: String) = buildString {
        for (b in s.toByteArray()) {
            val c = (b.toInt() and 0xff).toChar()
            if (c in 'a'..'z' || c in 'A'..'Z' || c in '0'..'9' || c in "-._~") append(c)
            else append('%').append("%02X".format(Locale.ROOT, b.toInt() and 0xff))
        }
    }

    private val SCHEME = Regex("^(?:[A-Za-z][A-Za-z0-9+.-]*://|(?:mailto|tel|sms|smsto|geo|bitcoin|market):)", RegexOption.IGNORE_CASE)

    private fun link(f: Field, v: String): String {
        if (v.any { it.isWhitespace() }) err("link", f)
        return if (SCHEME.containsMatchIn(v)) v else "https://$v"
    }

    private fun phone(f: Field, v: String): String {
        val n = v.squeeze("()./-")
        if (!Regex("\\+?[0-9]{3,15}").matches(n)) err("phone", f)
        return n
    }

    /** Digits with the country code, as wa.me wants them: no +, no zeros in front. */
    private fun worldPhone(f: Field, v: String): String {
        val all = phone(f, v)
        val n = if (all.startsWith("+")) all.drop(1) else if (all.startsWith("00")) all.drop(2) else all
        if (n.startsWith("0") || n.length < 8) err("country", f)
        return n
    }

    private fun email(f: Field, v: String): String {
        val part = "[^@,;:<>?&]+"
        if (v.any { it.isWhitespace() } || !Regex("$part@$part\\.$part").matches(v)) err("email", f)
        return v
    }

    /** An amount as whole part and decimals, without extra zeros in front. */
    private fun amount(f: Field, v: String, whole: Int, decimals: Int): Pair<String, String> {
        val m = Regex("([0-9]{1,$whole})(?:[.,]([0-9]{1,$decimals}))?").matchEntire(v)
        if (m == null || v.trim('0', '.', ',').isEmpty()) err("amount", f)
        return m.groupValues[1].trimStart('0').ifEmpty { "0" } to m.groupValues[2]
    }

    private val COORDINATES = Regex("([+-]?[0-9]{1,3}(?:\\.[0-9]+)?)\\s*[,;\\s]\\s*([+-]?[0-9]{1,3}(?:\\.[0-9]+)?)")

    /** "lat,lon" if [s] is a pair of coordinates, else null. */
    fun coordinates(s: String): String? {
        val (lat, lon) = (COORDINATES.matchEntire(s.trim()) ?: return null).destructured
        if (Math.abs(lat.toDouble()) > 90 || Math.abs(lon.toDouble()) > 180) return null
        return "${lat.trimStart('+')},${lon.trimStart('+')}"
    }

    /** The date, and whether a time was written. */
    private fun date(f: Field, v: String): Pair<LocalDateTime, Boolean> {
        val g = (Regex("([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[ T]([0-9]{2}):([0-9]{2}))?").matchEntire(v) ?: err("date", f)).groupValues
        val n = g.drop(1).map { it.toIntOrNull() ?: 0 }
        return try { LocalDateTime.of(n[0], n[1], n[2], n[3], n[4]) to g[4].isNotEmpty() } catch (e: DateTimeException) { err("date", f) }
    }

    private const val WIFI_SPECIAL = "\\;,:\""

    private fun wifi(k: Kind, v: Map<String, String>): String {
        val ssid = v.getValue("ssid"); val password = v.getValue("password"); val security = v.getValue("security")
        if (ssid.toByteArray().size > 32) err("ssid", k.field("ssid"))
        val plain = password.length in 8..63 && password.all { it in ' '..'~' }
        if (security.startsWith("wpa") && !plain && !Regex("[0-9A-Fa-f]{64}").matches(password)) err("wpa", k.field("password"))
        // T is "WPA" for WPA2 and WPA3 alike; R:1 = "only WPA3" (Wi-Fi Alliance, WPA3 specification, section 7.1).
        return "WIFI:" + mapOf("wpa" to "T:WPA;", "wpa3" to "T:WPA;R:1;", "wep" to "T:WEP;", "none" to "T:nopass;")[security] +
            "S:${esc(ssid, WIFI_SPECIAL)};" + (if (security != "none") "P:${esc(password, WIFI_SPECIAL)};" else "") +
            (if (v["hidden"] == "yes") "H:true;" else "") + ";"
    }

    private fun contact(k: Kind, v: Map<String, String>): String {
        fun has(key: String) = v.getValue(key).isNotEmpty()
        if (!has("first") && !has("last") && !has("org")) err("need_name")
        val full = listOf(v.getValue("first"), v.getValue("last")).filter { it.isNotEmpty() }.joinToString(" ").ifEmpty { v.getValue("org") }
        val lines = mutableListOf("BEGIN:VCARD", "VERSION:3.0", "N:${card(v.getValue("last"))};${card(v.getValue("first"))};;;", "FN:${card(full)}")
        if (has("org")) lines += "ORG:" + card(v.getValue("org"))
        if (has("title")) lines += "TITLE:" + card(v.getValue("title"))
        if (has("phone")) lines += "TEL:" + phone(k.field("phone"), v.getValue("phone"))
        if (has("email")) lines += "EMAIL:" + email(k.field("email"), v.getValue("email"))
        if (has("url")) lines += "URL:" + link(k.field("url"), v.getValue("url"))
        if (has("address")) lines += "ADR:;;${card(v.getValue("address"))};;;;"
        if (has("note")) lines += "NOTE:" + card(v.getValue("note"))
        return (lines + "END:VCARD").joinToString("\r\n")
    }

    private fun event(k: Kind, v: Map<String, String>): String {
        val (start, timed) = date(k.field("start"), v.getValue("start"))
        val written = v.getValue("end").takeIf { it.isNotEmpty() }?.let { date(k.field("end"), it) }
        val first: LocalDateTime; val last: LocalDateTime; val stamp: DateTimeFormatter; val tag: String
        if (v["allday"] == "yes" || !timed) {
            // The end day is the first day after the event.
            tag = ";VALUE=DATE:"; stamp = DateTimeFormatter.ofPattern("yyyyMMdd", Locale.ROOT)
            first = start.toLocalDate().atStartOfDay()
            last = (written?.first ?: start).toLocalDate().plusDays(1).atStartOfDay()
            if (last <= first) err("order")
        } else {
            if (written != null && !written.second) err("date", k.field("end"))
            tag = ":"; stamp = DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmm'00'", Locale.ROOT)
            first = start
            last = written?.first ?: start.plusHours(1)
            if (last < first) err("order")
        }
        val lines = mutableListOf("BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VEVENT", "SUMMARY:" + card(v.getValue("title")),
            "DTSTART" + tag + first.format(stamp), "DTEND" + tag + last.format(stamp))
        if (v.getValue("place").isNotEmpty()) lines += "LOCATION:" + card(v.getValue("place"))
        if (v.getValue("note").isNotEmpty()) lines += "DESCRIPTION:" + card(v.getValue("note"))
        return (lines + "END:VEVENT" + "END:VCALENDAR").joinToString("\r\n")
    }

    private val PROFILES = mapOf("instagram" to "instagram.com/", "facebook" to "facebook.com/", "tiktok" to "tiktok.com/@",
        "youtube" to "youtube.com/@", "x" to "x.com/", "telegram" to "t.me/", "linkedin" to "linkedin.com/in/",
        "github" to "github.com/", "paypal" to "paypal.me/")

    private fun social(k: Kind, v: Map<String, String>): String {
        val user = v.getValue("user").removePrefix("@")
        if (user.isEmpty() || user.any { it.isWhitespace() || it in "/?#@:" }) err("user", k.field("user"))
        return "https://" + PROFILES.getValue(v.getValue("network")) + url(user)
    }

    private fun iban(f: Field, v: String): String {
        val iban = v.squeeze().uppercase(Locale.ROOT)
        if (!Regex("[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}").matches(iban)) err("iban", f)
        val number = (iban.drop(4) + iban.take(4)).map { it.digitToInt(36).toString() }.joinToString("")
        if (BigInteger(number).mod(BigInteger.valueOf(97)) != BigInteger.ONE) err("iban", f)
        return iban
    }

    /** European Payments Council guideline EPC069-12, version 002 (UTF-8). */
    private fun sepa(k: Kind, v: Map<String, String>): String {
        for ((key, limit) in listOf("name" to 70, "text" to 140))
            if (v.getValue(key).let { it.codePointCount(0, it.length) } > limit) err("length", k.field(key), limit)
        val iban = iban(k.field("iban"), v.getValue("iban"))
        val bic = v.getValue("bic").squeeze().uppercase(Locale.ROOT)
        if (bic.isNotEmpty() && !Regex("[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?").matches(bic)) err("bic", k.field("bic"))
        val amount = if (v.getValue("amount").isEmpty()) "" else
            amount(k.field("amount"), v.getValue("amount"), 9, 2).let { (whole, cents) -> "EUR$whole.${cents.padEnd(2, '0')}" }
        return listOf("BCD", "002", "1", "SCT", bic, v.getValue("name"), iban, amount, "", "", v.getValue("text").replace("\n", " "))
            .dropLastWhile { it.isEmpty() }.joinToString("\n")
    }

    /** BIP 21. Bech32 addresses (bc1...) are written in small letters. */
    private fun bitcoin(k: Kind, v: Map<String, String>): String {
        var address = v.getValue("address").removePrefix("bitcoin:")
        if (Regex("[bB][cC]1[0-9A-Za-z]{11,87}").matches(address)) address = address.lowercase(Locale.ROOT)
        else if (!Regex("[13][1-9A-HJ-NP-Za-km-z]{25,34}").matches(address)) err("bitcoin", k.field("address"))
        val query = mutableListOf<String>()
        if (v.getValue("amount").isNotEmpty()) amount(k.field("amount"), v.getValue("amount"), 8, 8).let { (whole, part) ->
            query += "amount=" + whole + (if (part.trim('0').isEmpty()) "" else ".$part")
        }
        if (v.getValue("label").isNotEmpty()) query += "label=" + url(v.getValue("label"))
        return "bitcoin:$address" + (if (query.isEmpty()) "" else query.joinToString("&", "?"))
    }

    private fun otp(k: Kind, v: Map<String, String>): String {
        val secret = v.getValue("secret").squeeze("-").uppercase(Locale.ROOT).trimEnd('=')
        if (!Regex("[A-Z2-7]{8,}").matches(secret)) err("secret", k.field("secret"))
        val issuer = url(v.getValue("issuer"))
        return "otpauth://totp/$issuer:${url(v.getValue("account"))}?secret=$secret&issuer=$issuer"
    }

    private fun location(k: Kind, v: Map<String, String>): String {
        val where = coordinates(v.getValue("place"))
        if (v["app"] == "geo") return "geo:" + (where ?: err("coordinates", k.field("place")))
        return "https://www.google.com/maps/search/?api=1&query=" + url(where ?: v.getValue("place"))
    }

    /** The text inside the code: what a scanner reads. [CodeError] says what is missing or wrong. */
    fun payload(id: String, values: Map<String, String>): String {
        val k = kind(id)
        val v = clean(k, values)
        fun more(prefix: String, key: String) = v.getValue(key).let { if (it.isEmpty()) "" else prefix + url(it) }
        return when (id) {
            "link" -> link(k.field("url"), v.getValue("url"))
            "text" -> v.getValue("text")
            "wifi" -> wifi(k, v)
            "contact" -> contact(k, v)
            "whatsapp" -> "https://wa.me/" + worldPhone(k.field("phone"), v.getValue("phone")) + more("?text=", "message")
            "phone" -> "tel:" + phone(k.field("phone"), v.getValue("phone"))
            "sms" -> "SMSTO:" + phone(k.field("phone"), v.getValue("phone")) + v.getValue("message").let { if (it.isEmpty()) "" else ":$it" }
            "email" -> "mailto:" + email(k.field("to"), v.getValue("to")) +
                listOf(more("subject=", "subject"), more("body=", "body")).filter { it.isNotEmpty() }.let { if (it.isEmpty()) "" else it.joinToString("&", "?") }
            "location" -> location(k, v)
            "event" -> event(k, v)
            "social" -> social(k, v)
            "sepa" -> sepa(k, v)
            "bitcoin" -> bitcoin(k, v)
            "otp" -> otp(k, v)
            else -> prepare(id, v.getValue("data"))
        }
    }

    /** The same information for people, to print under a QR code (never the secret of a two-step login). */
    fun details(id: String, values: Map<String, String>, lang: String): String {
        val k = kind(id)
        if (k.group != "qr") return ""
        val v = clean(k, values)
        fun of(vararg keys: String) = keys.map { v.getValue(it) }
        fun unit(key: String, unit: String) = v.getValue(key).let { if (it.isEmpty()) "" else "$it $unit" }
        return when (id) {
            "wifi" -> listOf(text("wifi_details", lang, v.getValue("ssid")),
                if (v.getValue("password").isEmpty()) "" else text("password_details", lang, v.getValue("password")))
            "contact" -> listOf(of("first", "last").filter { it.isNotEmpty() }.joinToString(" ")) + of("title", "org", "phone", "email", "url", "address")
            "event" -> listOf(v.getValue("title"), v.getValue("start").let { if (v["allday"] == "yes") it.take(10) else it }, v.getValue("place"))
            "sepa" -> listOf(v.getValue("name"), iban(k.field("iban"), v.getValue("iban")), unit("amount", "EUR"), v.getValue("text"))
            "bitcoin" -> of("label", "address") + unit("amount", "BTC")
            "social" -> listOf(k.field("network").choices.first { it.first == v["network"] }.second[lang], "@" + v.getValue("user").removePrefix("@"))
            "otp" -> of("issuer", "account")
            "text" -> emptyList()
            else -> of(mapOf("link" to "url", "location" to "place", "email" to "to")[id] ?: "phone").map { it.replace(Regex("^https?://"), "") }
        }.filter { it.isNotEmpty() }.joinToString("\n")
    }

    // ---- barcodes: checking the data ----

    private fun digits(s: String) = s.isNotEmpty() && s.all { it in '0'..'9' }

    /** The GS1 check digit (EAN, UPC, ITF-14) that goes after [digits]. */
    fun checkDigit(digits: String): Char =
        '0' + (10 - digits.reversed().foldIndexed(0) { i, sum, c -> sum + (c - '0') * (if (i % 2 == 0) 3 else 1) } % 10) % 10

    /** [s] with its check digit: added when it has the length without it, checked when it is there. */
    private fun checked(s: String, full: Int): String {
        if (!digits(s)) err("digits")
        if (s.length == full - 1) return s + checkDigit(s)
        if (s.length != full) err("count", s.length, full - 1, full)
        val check = checkDigit(s.dropLast(1))
        if (s.last() != check) err("check", check)
        return s
    }

    /** The 11 digits (no check digit) that a number system and 6 UPC-E digits stand for. */
    fun upceToUpca(s: String): String {
        val n = s.take(1); val d = s.substring(1, 7)
        return n + when (d[5]) {
            in '0'..'2' -> d.take(2) + d[5] + "0000" + d.substring(2, 5)
            '3' -> d.take(3) + "00000" + d.substring(3, 5)
            '4' -> d.take(4) + "00000" + d[4]
            else -> d.take(5) + "0000" + d[5]
        }
    }

    private fun upce(typed: String): String {
        if (!digits(typed)) err("digits")
        val s = if (typed.length == 6) "0$typed" else typed
        if (s.length !in 7..8) err("count", s.length, 6, 8)
        if (s[0] !in "01") err("upce")
        val check = checkDigit(upceToUpca(s))
        if (s.length == 8 && s[7] != check) err("check", check)
        return s.take(7) + check
    }

    private fun isbn(typed: String): String {
        val s = typed.squeeze("-").uppercase(Locale.ROOT).removePrefix("ISBN").trimStart(':')
        if (Regex("[0-9]{9}[0-9X]").matches(s)) {
            if (s.withIndex().sumOf { (i, c) -> (10 - i) * (if (c == 'X') 10 else c - '0') } % 11 != 0) err("isbn")
            return checked("978" + s.take(9), 13)
        }
        if (!Regex("97[89][0-9]{10}").matches(s)) err("isbn")
        return checked(s, 13)
    }

    /** GS1 application identifiers whose length is fixed: number of digits. The rest are text of any length. */
    private val GS1_FIXED = mapOf("00" to 18, "01" to 14, "02" to 14, "11" to 6, "12" to 6, "13" to 6, "15" to 6, "16" to 6,
        "17" to 6, "20" to 2) + (310 until 370).associate { it.toString() to 6 }
    /** After these the next piece can follow directly; after any other one a separator (FNC1) is needed. */
    private val GS1_NO_SEPARATOR = setOf("00", "01", "02", "03", "04", "11", "12", "13", "14", "15", "16", "17", "18", "19", "20",
        "31", "32", "33", "34", "35", "36", "41")

    /** (identifier, value) pairs of "(01)...(10)...". */
    fun gs1Parts(s: String): List<Pair<String, String>> {
        val parts = Regex("\\(([0-9]{2,4})\\)([^()]+)").findAll(s).map { it.groupValues[1] to it.groupValues[2] }.toList()
        if (parts.isEmpty() || parts.joinToString("") { "(${it.first})${it.second}" } != s) err("gs1")
        return parts.map { (ai, raw) ->
            val v = raw.trim()
            if (v.isEmpty() || !v.all { it in '!'..'~' }) err("ascii")
            val size = GS1_FIXED[ai] ?: if (ai.length == 4) GS1_FIXED[ai.take(3)] else null
            if (size != null && (v.length != size || !digits(v))) err("gs1_digits", ai, size)
            if (ai in setOf("00", "01", "02")) checkDigit(v.dropLast(1)).let { if (it != v.last()) err("gs1_check", ai, it) }
            if (ai in setOf("11", "12", "13", "15", "16", "17") && !(v.substring(2, 4) in "01".."12" && v.substring(4) <= "31")) err("gs1_date", ai)
            ai to v
        }
    }

    private const val C39 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%"
    private const val CODABAR = "0123456789-$:/.+ABCD"

    /** The data as it goes in the barcode: check digits added, checked against the rules of its kind. */
    fun prepare(id: String, typed: String): String = when (id) {
        "ean13" -> checked(typed.squeeze("-"), 13)
        "ean8" -> checked(typed.squeeze("-"), 8)
        "upca" -> checked(typed.squeeze("-"), 12)
        "itf14" -> checked(typed.squeeze("-"), 14)
        "upce" -> upce(typed.squeeze("-"))
        "isbn" -> isbn(typed)
        "itf" -> typed.squeeze("-").also { if (!digits(it)) err("digits"); if (it.length % 2 != 0) err("even") }
        "gs1" -> gs1Parts(typed).let { parts ->
            parts.withIndex().joinToString("", "$FNC1") { (i, p) ->
                p.first + p.second + (if (i < parts.size - 1 && p.first.take(2) !in GS1_NO_SEPARATOR) "$FNC1" else "")
            }
        }
        "code39" -> typed.uppercase(Locale.ROOT).also { s -> if (!s.all { it in C39 }) err("code39") }
        "codabar" -> typed.uppercase(Locale.ROOT).let { if (Regex("[A-D].*[A-D]").matches(it)) it else "A${it}A" }
            .also { if (!Regex("[A-D][0-9$:/.+-]+[A-D]").matches(it)) err("codabar") }
        "code128" -> typed.also { s -> if (!s.all { it in ' '..'~' }) err("ascii") }
        "datamatrix" -> typed.also { s -> if (s.any { it.isSurrogate() }) err("emoji") }      // ZXing can't write them
        else -> typed
    }

    /** What to print under the bars for prepared [data] (nothing under square codes). */
    fun readable(id: String, data: String): String = when (id) {
        "ean13", "isbn" -> "${data[0]} ${data.substring(1, 7)} ${data.substring(7)}"
        "ean8" -> "${data.take(4)} ${data.substring(4)}"
        "upca" -> "${data[0]} ${data.substring(1, 6)} ${data.substring(6, 11)} ${data[11]}"
        "upce" -> "${data[0]} ${data.substring(1, 7)} ${data[7]}"
        "itf14" -> "${data[0]} ${data.substring(1, 3)} ${data.substring(3, 8)} ${data.substring(8, 13)} ${data[13]}"
        else -> if (kind(id).square) "" else data
    }

    // ---- barcodes: the bars. true = black; one entry per narrowest bar or space, without the white border ----

    /** Modules from bar and space widths ("212222"), starting with a bar. */
    private fun widths(s: String): List<Boolean> = s.flatMapIndexed { i, w -> List(w - '0') { i % 2 == 0 } }
    private fun bits(s: String) = s.map { it == '1' }

    /** Code 128: bar/space widths for values 0..105, then the stop pattern. */
    private val C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 " +
        "122132 122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 " +
        "321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 " +
        "211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 " +
        "213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 " +
        "121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 " +
        "241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 " +
        "412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 " +
        "211214 211232").split(" ")
    private const val C128_STOP = "2331112"

    /** Symbol values for [data], check symbol included. Set B for text, set C (two digits per symbol) wherever that makes
     *  the code shorter; [FNC1] is allowed anywhere. */
    fun code128Values(data: String): List<Int> {
        if (data.isEmpty()) err("need", kind("code128").fields[0])
        if (data.any { it !in ' '..'~' && it != FNC1 }) err("ascii")
        val n = data.length
        val far = 1 shl 30
        fun pair(i: Int) = i + 1 < n && data[i] in '0'..'9' && data[i + 1] in '0'..'9'
        // Fewest symbols from position i to the end: writing the next one in set B / set C, and being in either set.
        val writeB = IntArray(n + 1); val writeC = IntArray(n + 1)
        val inB = IntArray(n + 3); val inC = IntArray(n + 3)
        for (i in n - 1 downTo 0) {
            writeB[i] = 1 + inB[i + 1]
            writeC[i] = if (data[i] == FNC1) 1 + inC[i + 1] else if (pair(i)) 1 + inC[i + 2] else far
            inB[i] = minOf(writeB[i], 1 + writeC[i])
            inC[i] = minOf(writeC[i], 1 + writeB[i])
        }
        var useC = writeC[0] < writeB[0]
        val values = mutableListOf(if (useC) 105 else 104)
        var i = 0
        while (i < n) {
            if (useC && 1 + writeB[i] < writeC[i]) { useC = false; values += 100 }
            else if (!useC && 1 + writeC[i] < writeB[i]) { useC = true; values += 99 }
            if (data[i] == FNC1) { values += 102; i++ }
            else if (useC) { values += data.substring(i, i + 2).toInt(); i += 2 }
            else { values += data[i] - ' '; i++ }
        }
        values += values.withIndex().sumOf { (k, v) -> maxOf(1, k) * v } % 103
        return values
    }

    /** Code 128 modules for plain text (receipts use this directly). */
    fun code128(data: String): List<Boolean> = code128Values(data).flatMap { widths(C128[it]) } + widths(C128_STOP)

    private val EAN_L = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split(" ")
    private val EAN_R = EAN_L.map { p -> p.map { if (it == '1') '0' else '1' }.joinToString("") }
    private val EAN_G = EAN_R.map { it.reversed() }
    private val EAN13_SETS = "LLLLLL LLGLGG LLGGLG LLGGGL LGLLGG LGGLLG LGGGLL LGLGLG LGLGGL LGGLGL".split(" ")
    private val UPCE_SETS = "GGGLLL GGLGLL GGLLGL GGLLLG GLGGLL GLLGGL GLLLGG GLGLGL GLGLLG GLLGLG".split(" ")

    private fun eanHalf(digits: String, sets: String) = digits.zip(sets) { d, s ->
        (if (s == 'L') EAN_L else if (s == 'G') EAN_G else EAN_R)[d - '0']
    }.joinToString("")

    private val ITF_WIDE = "00110 10001 01001 11000 00101 10100 01100 00011 10010 01010".split(" ")
    private val C39_BITS = intArrayOf(0x034, 0x121, 0x061, 0x160, 0x031, 0x130, 0x070, 0x025, 0x124, 0x064, 0x109, 0x049, 0x148, 0x019,
        0x118, 0x058, 0x00D, 0x10C, 0x04C, 0x01C, 0x103, 0x043, 0x142, 0x013, 0x112, 0x052, 0x007, 0x106, 0x046, 0x016, 0x181, 0x0C1,
        0x1C0, 0x091, 0x190, 0x0D0, 0x085, 0x184, 0x0C4, 0x0A8, 0x0A2, 0x08A, 0x02A)
    private const val C39_STAR = 0x094
    private val CODABAR_BITS = intArrayOf(0x03, 0x06, 0x09, 0x60, 0x12, 0x42, 0x21, 0x24, 0x30, 0x48, 0x0C, 0x18, 0x45, 0x51, 0x54, 0x15,
        0x1A, 0x29, 0x0B, 0x0E)

    /** Bars and spaces from a number whose 1 bits are the wide ones (twice as wide). */
    private fun wideNarrow(bits: Int, count: Int) =
        widths((0 until count).joinToString("") { if ((bits shr (count - 1 - it)) and 1 == 1) "2" else "1" })

    private fun spaced(chars: List<Int>, count: Int) =
        chars.flatMapIndexed { i, b -> (if (i > 0) listOf(false) else emptyList()) + wideNarrow(b, count) }

    /** Modules of a barcode for data that went through [prepare]. */
    fun bars(id: String, data: String): List<Boolean> = when (id) {
        "code128", "gs1" -> code128(data)
        "ean13", "isbn" -> bits("101" + eanHalf(data.substring(1, 7), EAN13_SETS[data[0] - '0']) + "01010" +
            eanHalf(data.substring(7), "RRRRRR") + "101")
        "upca" -> bars("ean13", "0$data")
        "ean8" -> bits("101" + eanHalf(data.take(4), "LLLL") + "01010" + eanHalf(data.substring(4), "RRRR") + "101")
        "upce" -> bits("101" + eanHalf(data.substring(1, 7), UPCE_SETS[data[7] - '0'].let { s ->
            if (data[0] == '1') s.map { if (it == 'G') 'L' else 'G' }.joinToString("") else s
        }) + "010101")
        "itf", "itf14" -> bits("1010") + data.chunked(2).flatMap { p ->
            ITF_WIDE[p[0] - '0'].zip(ITF_WIDE[p[1] - '0']) { bar, space -> List(if (bar == '1') 3 else 1) { true } + List(if (space == '1') 3 else 1) { false } }.flatten()
        } + bits("11101")
        "code39" -> spaced(listOf(C39_STAR) + data.map { C39_BITS[C39.indexOf(it)] } + C39_STAR, 9)
        "codabar" -> spaced(data.map { CODABAR_BITS[CODABAR.indexOf(it)] }, 7)
        else -> throw IllegalArgumentException(id)
    }

    // ---- square codes, drawn by ZXing ----

    /** Rows of a square code (any QR content, Data Matrix, PDF417, Aztec), true = black, without the white border. */
    fun matrix(id: String, data: String, level: String = "M", columns: Int = 0): List<BooleanArray> = try {
        val plain = data.all { it.code < 128 }
        if (kind(id).group == "qr") {
            // Plain UTF-8, one character per byte: ZXing would write ñ as Latin-1 and leave the scanner guessing.
            val m = Encoder.encode(if (plain) data else String(data.toByteArray(), Charsets.ISO_8859_1), ErrorCorrectionLevel.valueOf(level)).matrix
            List(m.height) { y -> BooleanArray(m.width) { x -> m[x, y].toInt() == 1 } }
        } else {
            val hints = mutableMapOf<EncodeHintType, Any>(EncodeHintType.MARGIN to 0)
            if (!plain) hints[EncodeHintType.CHARACTER_SET] = "UTF-8"
            val format = when (id) {
                "datamatrix" -> BarcodeFormat.DATA_MATRIX.also {
                    hints[EncodeHintType.DATA_MATRIX_SHAPE] = SymbolShapeHint.FORCE_SQUARE
                    hints[EncodeHintType.DATA_MATRIX_COMPACT] = true
                }
                "pdf417" -> BarcodeFormat.PDF_417.also {
                    if (columns > 0) hints[EncodeHintType.PDF417_DIMENSIONS] = Dimensions(columns, columns, 3, 90)
                    if (data.any { it.isSurrogate() }) hints[EncodeHintType.PDF417_COMPACTION] = Compaction.BYTE   // its text mode refuses emoji
                }
                else -> BarcodeFormat.AZTEC
            }
            val m = MultiFormatWriter().encode(data, format, 0, 0, hints)
            List(m.height) { y -> BooleanArray(m.width) { x -> m[x, y] } }
        }
    } catch (e: WriterException) { throw CodeError("long") }      // more than the largest symbol holds
    catch (e: CodeError) { throw e }
    catch (e: IllegalArgumentException) { throw CodeError("long") }

    /** [matrix] narrow enough for the paper. */
    fun matrixFor(id: String, data: String, level: String, width: Int): List<BooleanArray> {
        val m = matrix(id, data, if (id == "sepa") "M" else level)       // the EPC guideline asks for M
        return if (id == "pdf417" && width / (m[0].size + 4) < 2) matrix(id, data, columns = maxOf(1, (width / 2 - 73) / 17)) else m
    }

    // ---- on paper ----

    /** White border on each side, in modules (GS1: 11 for EAN-13; ISO 18004: 4 for QR). */
    fun quiet(id: String) = when (id) { "ean13", "isbn" -> 11; "datamatrix", "pdf417" -> 2; "aztec" -> 1; else -> if (kind(id).square) 4 else 10 }

    /** Dots per square for a code [across] squares wide: small is half a millimetre, large fills the paper. */
    fun squareDots(id: String, across: Int, width: Int, size: String): Int {
        val fit = width / (across + 2 * quiet(id))
        return minOf(fit, when (size) { "small" -> if (id == "pdf417") 2 else 4; "medium" -> maxOf(3, width * 65 / 100 / across); else -> fit })
    }

    /** Dots per module for [count] modules, and whether it goes along the paper: when asked, or when the bars would be
     *  thinner than 2 dots across. */
    fun barLayout(id: String, count: Int, width: Int, size: String, turn: Boolean = false): Pair<Int, Boolean> {
        val total = count + 2 * quiet(id)
        val fit = width / total
        if (!turn && fit >= 2) return minOf(fit, when (size) { "small" -> 2; "medium" -> 3; else -> fit }) to false
        var dots = when (size) { "small" -> 2; "medium" -> 3; else -> if (turn) 4 else 3 }
        while (dots > 2 && total * dots > MAX_LINES) dots--
        if (total * dots > MAX_LINES) err("long")
        return dots to true
    }
}

/** Draws [Codes] for the paper, laid out like ipreent/codes.py. */
object CodeArt {
    private const val BAR_HEIGHT = 96            // 12 mm

    /** A picture ready to print; [dots] = width of the narrowest bar or square, [turned] = along the paper. */
    class Code(val bitmap: Bitmap, val dots: Int, val turned: Boolean, private val square: Boolean) {
        /** A warning when the code is so fine it may not scan, or null. */
        fun note(dpi: Int, lang: String): String? = if (dots >= 3) null else
            Codes.text(if (square) "thin_square" else "thin", lang, "%.2f".format(Locale.ROOT, dots / Protocol.dotsPerMm(dpi)))
    }

    private fun blank(width: Int, height: Int) = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }

    private fun stack(images: List<Bitmap>, width: Int): Bitmap {
        val out = blank(width, images.sumOf { it.height })
        val c = Canvas(out)
        var y = 0
        for (i in images) { c.drawBitmap(i, ((width - i.width) / 2).toFloat(), y.toFloat(), null); y += i.height }
        return out
    }

    private val black = Paint().apply { color = Color.BLACK; isAntiAlias = false }

    private fun squares(rows: List<BooleanArray>, dots: Int): Bitmap {
        val out = blank(rows[0].size * dots, rows.size * dots)
        val c = Canvas(out)
        rows.forEachIndexed { y, r -> r.forEachIndexed { x, on ->
            if (on) c.drawRect((x * dots).toFloat(), (y * dots).toFloat(), ((x + 1) * dots).toFloat(), ((y + 1) * dots).toFloat(), black)
        } }
        return out
    }

    private fun barStrip(mods: List<Boolean>, dots: Int, border: Int, height: Int): Bitmap {
        val out = blank((mods.size + 2 * border) * dots, height)
        val c = Canvas(out)
        mods.forEachIndexed { i, on -> if (on) c.drawRect(((border + i) * dots).toFloat(), 0f, ((border + i + 1) * dots).toFloat(), height.toFloat(), black) }
        return out
    }

    private fun caption(s: String, width: Int) = Imaging.textBitmap(s, width, 24f, centred = true)

    /** [size]: small, medium, large. Throws [Codes.CodeError] when the fields can't make a code. */
    fun make(id: String, values: Map<String, String>, width: Int, size: String, level: String = "M", caption: String = "",
             turn: Boolean = false, details: Boolean = false, lang: String = "en"): Code {
        val k = Codes.kind(id)
        val data = Codes.payload(id, values)
        val below = listOf(if (details) Codes.details(id, values, lang) else "", caption.trim()).filter { it.isNotEmpty() }.joinToString("\n")
        val border = Codes.quiet(id)
        if (k.square) {
            val rows = Codes.matrixFor(id, data, level, width)
            val dots = Codes.squareDots(id, rows[0].size, width, size)
            if (dots < 2) throw Codes.CodeError("long")
            val edge = blank(width, maxOf(8, border * dots))
            return Code(stack(listOf(edge, squares(rows, dots), edge) + (if (below.isEmpty()) emptyList() else listOf(caption(below, width))), width), dots, false, true)
        }
        val mods = Codes.bars(id, data)
        val (dots, turned) = Codes.barLayout(id, mods.size, width, size, turn)
        val label = if (id == "gs1") values.getValue("data").trim() else Codes.readable(id, data)
        if (turned) {
            val length = (mods.size + 2 * border) * dots
            val strip = stack(listOf(barStrip(mods, dots, border, minOf(160, width * 3 / 5)),
                caption(listOf(label, below).filter { it.isNotEmpty() }.joinToString("\n"), length)), length)
            val fits = if (strip.height > width) Bitmap.createBitmap(strip, 0, 0, length, width) else strip
            val along = Bitmap.createBitmap(fits, 0, 0, fits.width, fits.height, Matrix().apply { postRotate(90f) }, false)
            return Code(stack(listOf(along), width), dots, true, false)
        }
        return Code(stack(listOf(blank(width, 8), barStrip(mods, dots, border, BAR_HEIGHT)) +
            listOf(label, below).filter { it.isNotEmpty() }.map { caption(it, width) }, width), dots, false, false)
    }
}
