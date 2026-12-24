package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull

/*
 * Reading yt-dlp's JSON the way the desktop engine's Python does: a value "counts" when Python would
 * call it true, a number is an int or a float (never a bool), and a missing key is the same as null.
 */

/** A strict parser: yt-dlp's bare NA must fail here, so the caller can read it as null. */
val STRICT_JSON = Json

/** The value as Python's `str(value or "")` gives it: "" for null, false, 0, and an empty string. */
fun JsonElement?.text(): String = when (this) {
    null, JsonNull -> ""
    is JsonPrimitive -> when {
        isString -> content
        booleanOrNull != null -> if (booleanOrNull == true) "True" else ""
        doubleOrNull == 0.0 -> ""
        else -> content
    }
    else -> toString()
}

/** The number in an int or float field, or null for anything else (a bool, a string, null). */
fun JsonElement?.number(): Double? {
    val primitive = this as? JsonPrimitive ?: return null
    if (primitive is JsonNull || primitive.isString || primitive.booleanOrNull != null) return null
    return primitive.doubleOrNull
}

/** The value of an int field (Python's `isinstance(value, int)`), or null for floats, bools, and the rest. */
fun JsonElement?.integer(): Long? {
    val primitive = this as? JsonPrimitive ?: return null
    if (primitive is JsonNull || primitive.isString || primitive.booleanOrNull != null) return null
    val content = primitive.content
    if (content.any { it == '.' || it == 'e' || it == 'E' }) return null
    return content.toLongOrNull()
}

/** True when Python would call the value true. */
fun JsonElement?.truthy(): Boolean = when (this) {
    null, JsonNull -> false
    is JsonPrimitive -> if (isString) content.isNotEmpty() else booleanOrNull ?: (doubleOrNull != 0.0)
    is JsonArray -> isNotEmpty()
    is JsonObject -> isNotEmpty()
}

val JsonElement?.obj: JsonObject? get() = this as? JsonObject
val JsonElement?.array: JsonArray? get() = this as? JsonArray

/** The JSON object a page's script assigns after [mark] ("playerConfig = {...}"); null when there is none. */
fun jsonAfter(page: String, mark: Regex): JsonObject? {
    val start = mark.find(page)?.range?.last?.let { page.indexOf('{', it) }?.takeIf { it >= 0 } ?: return null
    var depth = 0
    var quoted = false
    var index = start
    while (index < page.length) {
        when (page[index]) {
            '\\' -> if (quoted) index++
            '"' -> quoted = !quoted
            '{' -> if (!quoted) depth++
            '}' -> if (!quoted && --depth == 0) {
                return runCatching { STRICT_JSON.parseToJsonElement(page.substring(start, index + 1)) }.getOrNull().obj
            }
        }
        index++
    }
    return null
}
