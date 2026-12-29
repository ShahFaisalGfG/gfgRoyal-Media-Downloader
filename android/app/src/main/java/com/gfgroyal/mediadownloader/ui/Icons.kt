package com.gfgroyal.mediadownloader.ui

import com.gfgroyal.kit.FRAME
import com.gfgroyal.kit.RING
import com.gfgroyal.kit.SHIELD
import com.gfgroyal.kit.lineIcon

// The icons of this app alone; those the gfgRoyal apps share are in the kit's GfgIcons.

/** Download in bold lines, for the button over a page; page.js draws the same on the page's own buttons. */
val BoldDownloadIcon by lineIcon("Download", "M12 4v10.5m0 0-4-4M12 14.5l4-4M5 17a3 3 0 0 0 3 3h8a3 3 0 0 0 3-3", line = 2.6f)

/** The ad blocking's shield while it blocks. */
val FilledShieldIcon by lineIcon("Shield on", SHIELD, filled = true)

/** Home: a house with rounded corners all around. */
val HomeIcon by lineIcon("Home", "M4 11.2a2 2 0 0 1 .7-1.5l6-5.2a2 2 0 0 1 2.6 0l6 5.2a2 2 0 0 1 .7 1.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" +
    "M9.5 20v-4.5a1.5 1.5 0 0 1 1.5-1.5h2a1.5 1.5 0 0 1 1.5 1.5V20")

/** Shuffle: two crossing paths with round bends and arrowheads. */
val ShuffleIcon by lineIcon("Shuffle", "M17 3.5l3.5 3.5-3.5 3.5M17 13.5l3.5 3.5-3.5 3.5M3.5 7h2.2a5 5 0 0 1 4.1 2.2l3.9 5.6a5 5 0 0 0 4.1 2.2h2.7" +
    "M3.5 17h2.2a5 5 0 0 0 3.6-1.5M14.2 8.5a5 5 0 0 1 3.6-1.5h2.7")

/** Repeat: two arrows around a rounded loop; [RepeatOneIcon] has a 1 inside it. */
val RepeatIcon by lineIcon("Repeat", REPEAT)
val RepeatOneIcon by lineIcon("Repeat one", REPEAT + "M11 10.6l1.4-.9v4.6")
private const val REPEAT = "M17 2.5l3.5 3.5-3.5 3.5M3.5 11v-1a4 4 0 0 1 4-4h13M7 21.5l-3.5-3.5 3.5-3.5M20.5 13v1a4 4 0 0 1-4 4h-13"

/** The web: a globe of round lines. */
val GlobeIcon by lineIcon("Globe", RING + "M12 3c2.4 2.5 3.8 5.6 3.8 9s-1.4 6.5-3.8 9c-2.4-2.5-3.8-5.6-3.8-9s1.4-6.5 3.8-9zM3.6 9h16.8M3.6 15h16.8")

/** The Library: a stack with a note on it. */
val SongsIcon by lineIcon("Songs", STACK + "M13.6 11.9a1.7 1.7 0 1 1-3.4 0a1.7 1.7 0 1 1 3.4 0zV6.8h2.9")

/** A stack with a play sign on it. */
val VideosIcon by lineIcon("Videos", STACK + "M12.3 7.9v4.2a.5.5 0 0 0 .8.4l3.2-2.1a.5.5 0 0 0 0-.8l-3.2-2.1a.5.5 0 0 0-.8.4z")

val CaptionsIcon by lineIcon("Captions", FRAME, detail = "M10.4 10.3a2 2 0 1 0 0 3.4M17 10.3a2 2 0 1 0 0 3.4")

/** HQ in a frame. */
val QualityIcon by lineIcon("Quality", FRAME,
    detail = "M6.6 9.6v4.8M10.2 9.6v4.8M6.6 12h3.6M17.4 11.4v1.2a1.8 1.8 0 0 1-3.6 0v-1.2a1.8 1.8 0 0 1 3.6 0zM16.3 13.5l1.2 1.2")

/** Words in a speech bubble. */
val LyricsIcon by lineIcon("Lyrics",
    "M6 4h12a3 3 0 0 1 3 3v7.5a3 3 0 0 1-3 3h-6.5l-3.6 2.8a.6.6 0 0 1-.9-.5V17.5H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3zM8 8.9h8M8 12.7h5")

val TranslateIcon by lineIcon("Translate",
    "M3.8 6.5h9.4M8.5 4.3v2.2M11 6.5c-.7 3.8-3 6.8-6.5 8.5M6.2 9.8c1 2.2 2.7 3.9 4.9 5M12.5 20l3.6-8.8a1 1 0 0 1 1.8 0L21.5 20M13.9 17h6.2")

/** A video camera. */
val CameraIcon by lineIcon("Camera",
    "M6 6.5h6.5a3 3 0 0 1 3 3v5a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3v-5a3 3 0 0 1 3-3z" +
    "M15.5 10.5l3.7-2.3a1.2 1.2 0 0 1 1.8 1v5.6a1.2 1.2 0 0 1-1.8 1l-3.7-2.3")

/** Play in a circle. */
val PlayIcon by lineIcon("Play", RING + "M10.3 9.2v5.6a.6.6 0 0 0 .9.5l4.4-2.8a.6.6 0 0 0 0-1l-4.4-2.8a.6.6 0 0 0-.9.5z")

/** A download from the cloud. */
val CloudIcon by lineIcon("Cloud", "M7 18.5a4.5 4.5 0 0 1-.6-8.9a6 6 0 0 1 11.5 1.1A4 4 0 0 1 18 18.5M12 11.5v8M9.2 16.9l2.8 2.8l2.8-2.8")

/** A seal with an exclamation mark. */
val NewIcon by lineIcon("New",
    "M8.8 4.2Q8.6 4.3 9.3 3.2Q10 2 12 2Q14 2 14.7 3.2Q15.4 4.3 15.2 4.2Q15 4.2 16.3 3.8Q17.6 3.5 19.1 4.9Q20.5 6.4 20.2 7.7Q19.8 9 19.8 8.8" +
    "Q19.7 8.6 20.8 9.3Q22 10 22 12Q22 14 20.8 14.7Q19.7 15.4 19.8 15.2Q19.8 15 20.2 16.3Q20.5 17.6 19.1 19.1Q17.6 20.5 16.3 20.2" +
    "Q15 19.8 15.2 19.8Q15.4 19.7 14.7 20.8Q14 22 12 22Q10 22 9.3 20.8Q8.6 19.7 8.8 19.8Q9 19.8 7.7 20.2Q6.4 20.5 4.9 19.1Q3.5 17.6 3.8 16.3" +
    "Q4.2 15 4.2 15.2Q4.3 15.4 3.2 14.7Q2 14 2 12Q2 10 3.2 9.3Q4.3 8.6 4.2 8.8Q4.2 9 3.8 7.7Q3.5 6.4 4.9 4.9Q6.4 3.5 7.7 3.8Q9 4.2 8.8 4.2z" +
    "M12 8v4.5M12 15.9h.01")

val SparklesIcon by lineIcon("Sparkles",
    "M9.5 5.5l1.4 3.7a2.2 2.2 0 0 0 1.4 1.4l3.7 1.4l-3.7 1.4a2.2 2.2 0 0 0-1.4 1.4L9.5 18.5l-1.4-3.7a2.2 2.2 0 0 0-1.4-1.4L3 12l3.7-1.4" +
    "a2.2 2.2 0 0 0 1.4-1.4zM18 3.5v4M16 5.5h4M18.5 16.8v3.4M16.8 18.5h3.4")

/** DNS: two servers. */
val ServerIcon by lineIcon("Server",
    "M5.5 4h13a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2zM7.5 7.5h.01" +
    "M5.5 13h13a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2zM7.5 16.5h.01")

val TagIcon by lineIcon("Tag",
    "M4 5.7v5a3 3 0 0 0 .9 2.1l6.7 6.7a2.6 2.6 0 0 0 3.7 0l4.2-4.2a2.6 2.6 0 0 0 0-3.7L12.8 4.9A3 3 0 0 0 10.7 4h-5A1.7 1.7 0 0 0 4 5.7z" +
    "M8.5 8.5h.01")

val ZoomIcon by lineIcon("Zoom", "M17 10.5a6.5 6.5 0 1 1-13 0a6.5 6.5 0 1 1 13 0zM15.3 15.3l4.7 4.7M10.5 8v5M8 10.5h5")

val PersonIcon by lineIcon("Person", RING + "M14.8 9.9a2.8 2.8 0 1 1-5.6 0a2.8 2.8 0 1 1 5.6 0zM6.2 18.7a7 7 0 0 1 11.6 0")

val ChargingIcon by lineIcon("Charging",
    "M9.5 5.5h5A2.5 2.5 0 0 1 17 8v10.5a2.5 2.5 0 0 1-2.5 2.5h-5A2.5 2.5 0 0 1 7 18.5V8a2.5 2.5 0 0 1 2.5-2.5zM11 3h2" +
    "M12.7 9.8l-2.3 3.3a.3.3 0 0 0 .2.5h2.8a.3.3 0 0 1 .2.5l-2.3 3.3")

val CircleIcon by lineIcon("Circle", RING)

private const val STACK = "M3 8.5V18a3 3 0 0 0 3 3h9.5M10 3h8a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-8a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3z"
