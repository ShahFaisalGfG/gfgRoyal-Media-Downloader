package com.gfgroyal.mediadownloader.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

/** Download: an arrow into a tray, all in round lines. */
val DownloadIcon = downloadIcon(2f)

/** Download in bold lines, for the button over a page; page.js draws the same on the page's own buttons. */
val BoldDownloadIcon = downloadIcon(2.6f)

/** Home: a house with rounded corners all around. */
val HomeIcon = lineIcon("Home", "M4 11.2a2 2 0 0 1 .7-1.5l6-5.2a2 2 0 0 1 2.6 0l6 5.2a2 2 0 0 1 .7 1.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" +
    "M9.5 20v-4.5a1.5 1.5 0 0 1 1.5-1.5h2a1.5 1.5 0 0 1 1.5 1.5V20", 2f)

/** Groups of tabs: four rounded squares. */
val GroupsIcon = lineIcon("Groups", listOf(4 to 4, 13.5 to 4, 4 to 13.5, 13.5 to 13.5).joinToString("") { (x, y) ->
    "M$x ${y.toDouble() + 2}a2 2 0 0 1 2-2h2.5a2 2 0 0 1 2 2v2.5a2 2 0 0 1-2 2h-2.5a2 2 0 0 1-2-2z" }, 2f)

/** The ad blocking's shield, with rounded corners; filled while it blocks. */
val ShieldIcon = lineIcon("Shield", SHIELD, 2f)
val FilledShieldIcon = lineIcon("Shield on", SHIELD, 2f, filled = true)
private const val SHIELD = "M11 3.9a2.6 2.6 0 0 1 2 0l4.6 1.8a2.3 2.3 0 0 1 1.4 2.1v4c0 3.7-2.4 6.7-5.8 8.3a2.8 2.8 0 0 1-2.4 0c-3.4-1.6-5.8-4.6-5.8-8.3v-4a2.3 2.3 0 0 1 1.4-2.1z"

private fun downloadIcon(line: Float) =
    lineIcon("Download", "M12 4v10.5m0 0-4-4M12 14.5l4-4M5 17a3 3 0 0 0 3 3h8a3 3 0 0 0 3-3", line)

private fun lineIcon(name: String, path: String, line: Float, filled: Boolean = false) = ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f).addPath(
    PathParser().parsePathString(path).toNodes(),
    fill = if (filled) SolidColor(Color.Black) else null, stroke = SolidColor(Color.Black), strokeLineWidth = line, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round,
).build()
