package com.gfgroyal.mediadownloader.download

import com.gfgroyal.mediadownloader.core.Snapshot
import com.gfgroyal.mediadownloader.core.text
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** What a download is called, and its picture's address. */
data class JobName(val title: String = "", val thumbnail: String = "") {
    /** With what the site gave in [snap], a list's own for several videos. */
    fun with(snap: Snapshot): JobName =
        if (snap.itemCount > 1) JobName(snap.playlistTitle.ifEmpty { title }.ifEmpty { snap.title }, thumbnail.ifEmpty { snap.thumbnail })
        else JobName(snap.title.ifEmpty { title }, snap.thumbnail.ifEmpty { thumbnail })

    fun toDetails(): JsonObject = buildJsonObject {
        put("title", JsonPrimitive(title))
        put("thumbnail", JsonPrimitive(thumbnail))
    }

    companion object {
        /** From a page video's details, or from [toDetails]. */
        fun of(details: JsonObject): JobName = JobName(details["title"].text(), details["thumbnail"].text())
    }
}
