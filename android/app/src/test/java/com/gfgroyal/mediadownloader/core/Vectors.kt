package com.gfgroyal.mediadownloader.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** The vectors android/scripts/make_engine_vectors.py writes from the desktop engine. */
object Vectors {
    fun load(name: String): JsonElement {
        val stream = Vectors::class.java.getResourceAsStream("/vectors/$name") ?: error("missing vector file $name")
        return STRICT_JSON.parseToJsonElement(stream.bufferedReader(Charsets.UTF_8).readText())
    }
}

val JsonElement.string: String get() = jsonPrimitive.content
val JsonElement.strings: List<String> get() = jsonArray.map { it.jsonPrimitive.content }
fun JsonElement.field(key: String): JsonElement = jsonObject[key] ?: error("no $key in $this")

/** [plain] without the fields that hold nothing, which Python writes and Kotlin leaves out. */
fun withoutNulls(element: JsonElement?): Any? = when (element) {
    is JsonObject -> element.filterValues { it !is JsonNull }.mapValues { withoutNulls(it.value) }
    is JsonArray -> element.map(::withoutNulls)
    else -> plain(element)
}

/** A JSON value as a plain Kotlin value, numbers as Double, so Python's 1 and 1.0 compare equal. */
fun plain(element: JsonElement?): Any? = when (element) {
    null -> null
    is JsonObject -> element.mapValues { plain(it.value) }
    is JsonArray -> element.map(::plain)
    is JsonPrimitive -> when {
        element.isString -> element.content
        element.booleanOrNull != null -> element.booleanOrNull
        element.doubleOrNull != null -> element.doubleOrNull
        else -> null
    }
}
