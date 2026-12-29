// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "MediaKind.js" as MediaKind

// One video (or song) of a playlist, under its download in the queue: its number, thumbnail, title,
// and how it is doing, in words with an icon as well as color. The one downloading shows its
// progress; a saved one plays on a double-click or its thumbnail's Play. Its own button acts on it
// alone: Pause while it downloads or waits, Resume once paused, Download first while it waits, and
// Try again once it couldn't download.
Rectangle {
    id: entry

    signal menuRequested(int jobId, string itemId)
    // Play this saved video, with the rest of its playlist queued after it.
    signal playRequested(int jobId, string path)
    signal downloadAgainRequested(string url, string kind)

    required property int index
    required property int jobId
    required property string itemId
    required property int number
    required property string title
    required property string url
    required property string kind
    required property string thumbnail
    required property string entryState
    required property string statusText
    required property real progress
    required property string detail
    required property string lastFile
    required property string format
    required property var facts
    required property string duration
    required property bool canPauseItem
    required property bool canResumeItem
    required property bool canFirstItem
    required property bool canRetryItem
    required property bool deleted
    required property bool canRedownload
    required property bool inVault
    property bool current: false

    readonly property bool _active: entry.entryState === "active"
    readonly property string _noun: MediaKind.noun(entry.kind)
    readonly property color _tone: {
        switch (entry.entryState) {
        case "done":
        case "archived": return entry.deleted ? Theme.textMuted : Theme.success
        case "failed":   return Theme.danger
        case "skipped":
        case "deferred": return Theme.warning
        case "active":   return Theme.accent
        default:         return Theme.textMuted
        }
    }
    readonly property string _icon: {
        switch (entry.entryState) {
        case "done":     return entry.deleted ? "delete" : "completed"
        case "archived": return entry.deleted ? "delete" : "history"
        case "failed":   return "error"
        case "skipped":  return "skip"
        case "deferred": return "clock"
        case "active":   return "download"
        case "held":     return "pause"
        default:         return "clock"
        }
    }

    implicitHeight: Math.max(Theme.rowEntry, texts.implicitHeight + 2 * Theme.spaceSm)
    color: "transparent"

    Accessible.role: Accessible.ListItem
    Accessible.name: MediaKind.noun(entry.kind).charAt(0).toUpperCase() + MediaKind.noun(entry.kind).slice(1) + " "
        + entry.number + ", " + entry.title + ", "
        + entry.statusText + (entry.detail ? ", " + entry.detail : "")

    HoverHandler { id: hover }

    RowBackground {
        anchors.fill: parent
        z: -2
        hovered: hover.hovered
        focused: entry.current && !!entry.ListView.view && entry.ListView.view.activeFocus
    }

    RowLayout {
        anchors.fill: parent
        // Indented under its download's thumbnail, so the rows read as that download's.
        anchors.leftMargin: Theme.spaceSm + (entry.inVault ? 2 : 1) * Theme.indent
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceSm

        Text {
            textFormat: Text.PlainText
            Layout.preferredWidth: 28
            text: entry.number
            horizontalAlignment: Text.AlignRight
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            Accessible.ignored: true
        }
        Thumb {
            Layout.preferredWidth: Theme.thumbSmallWidth
            Layout.preferredHeight: Theme.thumbSmallHeight
            source: entry.thumbnail
            secret: entry.inVault
            kind: entry.kind
            duration: entry.duration
            opacity: entry.deleted ? 0.75 : 1
            playable: entry.lastFile.length > 0
            onPlayRequested: entry.playRequested(entry.jobId, entry.lastFile)
        }
        ColumnLayout {
            id: texts
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: 2

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: entry.title
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                // Not saved and not on its way: dimmed.
                color: entry.deleted || ["pending", "held", "skipped"].indexOf(entry.entryState) >= 0 ? Theme.textMuted : Theme.text
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                ToolTip.visible: titleHover.hovered && truncated
                ToolTip.text: entry.title
                ToolTip.delay: 700
                HoverHandler { id: titleHover }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceXs

                Icon {
                    name: entry._icon
                    size: Theme.iconSm
                    color: entry._tone
                }
                Text {
                    textFormat: Text.PlainText
                    text: entry.statusText
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    font.weight: entry._active ? Font.DemiBold : Font.Normal
                    color: entry._tone
                }
                // A saved file's facts (format, length, size, CC, lyrics) in place of a bare "Saved".
                FactsRow {
                    Layout.leftMargin: Theme.spaceXs
                    visible: entry.facts.length > 0
                    facts: entry.facts
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    visible: entry.detail.length > 0
                    text: Theme.dot.trim() + "  " + entry.detail
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: Theme.textMuted
                    elide: Text.ElideRight
                }
                Item { Layout.fillWidth: true; visible: entry.detail.length === 0 }
            }
            // Shown only for the video downloading; it takes no room on the rest of the list.
            ProgressBar {
                Layout.fillWidth: true
                Layout.preferredHeight: 3
                visible: entry._active
                from: 0
                to: 1
                value: Math.max(0, entry.progress)
                indeterminate: entry.progress < 0
                Accessible.name: "Progress of " + entry.title
            }
        }

        AppButton {
            Accessible.description: entry.title
            visible: entry.canFirstItem
            kind: "ghost"
            compact: true
            iconName: "up"
            toolTipText: "Download this " + entry._noun + " first"
            onClicked: queueController.firstEntry(entry.jobId, entry.itemId)
        }
        AppButton {
            Accessible.description: entry.title
            visible: entry.canPauseItem
            kind: "ghost"
            compact: true
            iconName: "pause"
            toolTipText: "Pause this " + entry._noun + "; the rest of the list goes on"
            onClicked: queueController.pauseEntry(entry.jobId, entry.itemId)
        }
        AppButton {
            Accessible.description: entry.title
            visible: entry.canResumeItem
            kind: "ghost"
            compact: true
            iconName: "play"
            toolTipText: "Resume this " + entry._noun
            onClicked: queueController.resumeEntry(entry.jobId, entry.itemId)
        }
        AppButton {
            Accessible.description: entry.title
            visible: entry.canRetryItem
            kind: "ghost"
            compact: true
            iconName: "refresh"
            toolTipText: "Try this " + entry._noun + " again"
            onClicked: queueController.retryEntry(entry.jobId, entry.itemId)
        }
        AppButton {
            Accessible.description: entry.title
            visible: entry.canRedownload && entry.deleted
            kind: "ghost"
            compact: true
            iconName: "download"
            toolTipText: "Download again"
            onClicked: entry.downloadAgainRequested(entry.url, entry.kind)
        }
        AppButton {
            Accessible.description: entry.title
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: entry.menuRequested(entry.jobId, entry.itemId)
        }
    }

    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (entry.ListView.view) entry.ListView.view.currentIndex = entry.index
            if (mouse.button === Qt.RightButton) entry.menuRequested(entry.jobId, entry.itemId)
        }
        onDoubleClicked: if (entry.lastFile.length > 0) entry.playRequested(entry.jobId, entry.lastFile)
    }
}
