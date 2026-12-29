// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "MediaKind.js" as MediaKind

// One download in the queue: thumbnail, title, where it stands, and its buttons. Status is always
// spelled out in text with an icon, never by color alone; a failure that the user can fix offers
// its fix as a button (sign in, update the tools, choose another folder). A playlist's button shows
// or hides its videos, listed under it (EntryItem).
Rectangle {
    id: job

    signal fixRequested(int jobId, string action)
    signal menuRequested(int jobId)
    signal expandToggled(int jobId, bool expanded)
    // Its link again, in whatever quality or type is picked this time.
    // Play a finished playlist's saved videos in order.
    signal playAllRequested(int jobId)
    // Ctrl+click or its mark picks this download; Shift+click picks the rows up to it.
    signal selectToggled(int jobId, int index)
    signal rowClicked(int index, int modifiers)

    required property int index
    required property int jobId
    required property string title
    required property string url
    required property string site
    required property string kind
    required property string thumbnail
    required property string jobState
    required property string statusText
    required property real progress
    required property string detail
    required property string itemText
    required property string message
    required property string action
    required property bool canPause
    required property bool canResume
    required property bool canRetry
    required property bool canFirst
    required property int entryCount
    required property bool expanded
    required property string lastFile
    required property string format
    required property var facts
    required property string duration
    // Listed under its unlocked vault.
    required property bool inVault
    property bool current: false
    property bool selected: false
    // Some download is picked, so every row shows its mark.
    property bool selecting: false

    // The keyboard's current row in a list that has focus.
    readonly property bool _focused: job.current && !!job.ListView.view && job.ListView.view.activeFocus
    readonly property bool _running: job.jobState === "running" || job.jobState === "retry_wait"
    readonly property color _tone: {
        switch (job.jobState) {
        case "done":       return Theme.success
        case "failed":     return Theme.danger
        case "needs_auth": return Theme.warning
        case "running":    return Theme.accent
        default:           return Theme.textMuted
        }
    }
    readonly property string _icon: {
        switch (job.jobState) {
        case "done":       return "completed"
        case "failed":     return "error"
        case "needs_auth": return "key"
        case "paused":     return "pause"
        case "cancelled":  return "cancel"
        case "scheduled":
        case "waiting_live": return "clock"
        case "running":    return "download"
        default:           return "more"
        }
    }
    readonly property string _fixText: job.action === "signin" ? "Sign in"
        : job.action === "update_tools" || job.action === "repair_tools" ? "Update tools"
        : job.action === "choose_folder" ? "Choose folder"
        : job.action === "open_browser" ? "Open in Browser" : ""

    implicitHeight: Math.max(Theme.rowJob, texts.implicitHeight + 2 * Theme.spaceSm)
    color: "transparent"

    Accessible.role: Accessible.ListItem
    Accessible.name: job.title + ", " + MediaKind.noun(job.kind) + ", " + job.statusText
        + (job.detail ? ", " + job.detail : "")
    Accessible.selectable: true
    Accessible.selected: job.selected

    HoverHandler { id: hover }

    RowBackground {
        anchors.fill: parent
        z: -2
        hovered: hover.hovered
        focused: job._focused
        selected: job.selected
        card: true
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm + (job.inVault ? Theme.indent : 0)
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        Thumb {
            Layout.preferredWidth: Theme.thumbLargeWidth
            Layout.preferredHeight: Theme.thumbLargeHeight
            source: job.thumbnail
            secret: job.inVault
            kind: job.kind
            duration: job.duration
            // A playlist, channel, or several links: a stack, with its count.
            stack: job.entryCount > 0
            count: job.entryCount
            playable: job.jobState === "done" && job.lastFile.length > 0
            onPlayRequested: job.entryCount > 0 ? job.playAllRequested(job.jobId) : playerController.play(job.lastFile)

            SelectMark {
                checked: job.selected
                shown: job.selecting || hover.hovered || job._focused
                itemName: job.title
                onToggled: job.selectToggled(job.jobId, job.index)
            }
        }

        ColumnLayout {
            id: texts
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: 3

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: job.title
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                ToolTip.visible: titleHover.hovered && truncated
                ToolTip.text: job.title
                ToolTip.delay: 700
                HoverHandler { id: titleHover }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Icon {
                    name: job._icon
                    size: Theme.iconSm
                    color: job._tone
                }
                Text {
                    textFormat: Text.PlainText
                    text: job.statusText
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    font.weight: Font.DemiBold
                    color: job._tone
                }
                // A finished file's facts; its message ("1 video saved") would only repeat them.
                FactsRow {
                    Layout.leftMargin: Theme.spaceXs
                    visible: job.facts.length > 0
                    facts: job.facts
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    visible: job.facts.length === 0
                    text: [job.itemText, job.detail].filter(part => part.length > 0).join(Theme.dot)
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: job.jobState === "failed" ? Theme.danger : Theme.textMuted
                    elide: Text.ElideRight
                    ToolTip.visible: detailHover.hovered && truncated
                    ToolTip.text: text
                    ToolTip.delay: 700
                    HoverHandler { id: detailHover }
                }
            }
            // Keeps its room while hidden, so the text above doesn't move when a download starts or ends.
            ProgressBar {
                Layout.fillWidth: true
                Layout.preferredHeight: 4
                opacity: job._running ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.motionMedium } }
                from: 0
                to: 1
                value: Math.max(0, job.progress)
                indeterminate: job.progress < 0
                Accessible.name: "Progress of " + job.title
            }
        }

        AppButton {
            Accessible.description: job.title
            visible: job._fixText.length > 0 && (job.jobState === "failed" || job.jobState === "needs_auth" || job.jobState === "paused")
            text: job._fixText
            iconName: job.action === "signin" ? "key" : job.action === "choose_folder" ? "folder"
                : job.action === "open_browser" ? "globe" : "repair"
            onClicked: job.fixRequested(job.jobId, job.action)
        }
        AppButton {
            Accessible.description: job.title
            visible: job.entryCount > 0
            kind: "ghost"
            compact: true
            text: MediaKind.count(job.entryCount, job.kind)
            iconName: job.expanded ? "chevronDown" : "chevronRight"
            Accessible.name: (job.expanded ? "Hide the " : "Show the ") + text
            onClicked: job.expandToggled(job.jobId, !job.expanded)
        }
        // In the same order as a playlist video's buttons (EntryItem): Download first, then Pause or Resume.
        AppButton {
            Accessible.description: job.title
            visible: job.canFirst
            kind: "ghost"
            compact: true
            iconName: "up"
            toolTipText: "Download first"
            onClicked: queueController.downloadFirst(job.jobId)
        }
        AppButton {
            Accessible.description: job.title
            visible: job.canPause
            kind: "ghost"
            compact: true
            iconName: "pause"
            toolTipText: "Pause (Space)"
            onClicked: queueController.pause(job.jobId)
        }
        AppButton {
            Accessible.description: job.title
            visible: job.canResume
            kind: "ghost"
            compact: true
            iconName: "play"
            toolTipText: "Resume (Space)"
            onClicked: queueController.resume(job.jobId)
        }
        AppButton {
            Accessible.description: job.title
            visible: job.canRetry && job.jobState !== "done"
            kind: "ghost"
            compact: true
            iconName: "refresh"
            toolTipText: "Try again"
            onClicked: queueController.retry(job.jobId)
        }
        AppButton {
            Accessible.description: job.title
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: job.menuRequested(job.jobId)
        }
    }

    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (job.ListView.view) job.ListView.view.currentIndex = job.index
            if (mouse.button === Qt.RightButton) job.menuRequested(job.jobId)
            else job.rowClicked(job.index, mouse.modifiers)
        }
        // What it saved plays on a double-click, as on its thumbnail's Play.
        onDoubleClicked: function (mouse) {
            if (mouse.button === Qt.LeftButton && job.jobState === "done" && job.lastFile.length > 0)
                job.entryCount > 0 ? job.playAllRequested(job.jobId) : playerController.play(job.lastFile)
        }
    }
}
