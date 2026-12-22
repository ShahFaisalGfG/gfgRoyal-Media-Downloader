// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "MediaKind.js" as MediaKind

// One file in the Library: cover, title, details, Show in folder, and More. It plays (a picture
// opens) on a double-click, Enter, or its thumbnail's Play. Inside an open playlist, channel, or post
// group it is indented under the group and numbered by its place in the list.
Rectangle {
    id: record

    signal playRequested(string path, string groupKey)
    signal menuRequested(int historyId, string url, bool missing, string kind, string title)
    signal selectToggled(int historyId, int index)
    signal rangeRequested(int index)

    required property int index
    required property int historyId
    required property string groupKey
    required property string title
    required property string uploader
    required property string site
    required property string kind
    required property string path
    required property string fileName
    required property string sizeText
    required property string dateText
    required property string durationText
    required property string qualityText
    required property string url
    required property bool missing
    required property string thumbnail
    required property string format
    required property var facts
    required property int number
    required property bool inGroup
    property bool current: false
    property bool selected: false
    // Some file is picked, so every row shows its mark.
    property bool selecting: false
    // The keyboard's current row in a list that has focus.
    readonly property bool _focused: record.current && !!record.ListView.view && record.ListView.view.activeFocus

    implicitHeight: Math.max(record.inGroup ? Theme.rowEntry : Theme.rowLibrary, texts.implicitHeight + 2 * Theme.spaceSm)
    color: "transparent"
    Accessible.role: Accessible.ListItem
    Accessible.name: (record.inGroup ? record.number + ", " : "") + record.title
        + ", " + MediaKind.noun(record.kind) + (record.missing ? ", file moved or deleted" : "")
    Accessible.selectable: true
    Accessible.selected: record.selected
    HoverHandler { id: rowHover }

    RowBackground {
        anchors.fill: parent
        z: -2
        hovered: rowHover.hovered
        focused: record._focused
        selected: record.selected
        card: true
    }

    RowLayout {
        anchors.fill: parent
        // Inside a group, the files sit under the group's cover, numbered.
        anchors.leftMargin: record.inGroup ? Theme.spaceSm + Theme.indent : Theme.spaceSm
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        Text {
            textFormat: Text.PlainText
            visible: record.inGroup
            Layout.preferredWidth: 28
            text: record.number
            horizontalAlignment: Text.AlignRight
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            Accessible.ignored: true
        }
        Thumb {
            Layout.preferredWidth: record.inGroup ? Theme.thumbSmallWidth : Theme.thumbLargeWidth
            Layout.preferredHeight: record.inGroup ? Theme.thumbSmallHeight : Theme.thumbLargeHeight
            source: record.thumbnail
            kind: record.kind
            duration: record.durationText
            playable: !record.missing && record.kind !== "photo"
            onPlayRequested: record.playRequested(record.path, record.groupKey)
            // Faded, though not so far that the white length chip on it drops below 4.5:1.
            opacity: record.missing ? 0.75 : 1

            SelectMark {
                checked: record.selected
                shown: record.selecting || rowHover.hovered || record._focused
                itemName: record.title
                onToggled: record.selectToggled(record.historyId, record.index)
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
                text: record.title
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: record.inGroup ? Font.Normal : Font.DemiBold
                color: record.missing ? Theme.textMuted : Theme.text
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                ToolTip.visible: titleHover.hovered && truncated
                ToolTip.text: record.title
                ToolTip.delay: 700
                HoverHandler { id: titleHover }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                // The file's facts with their icons (format, length, size, CC, lyrics), then who and when.
                FactsRow {
                    visible: !record.missing && record.facts.length > 0
                    facts: record.facts
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: record.missing ? "Moved or deleted: " + record.fileName
                        : [record.facts.length > 0 ? "" : record.sizeText,
                           record.inGroup ? "" : record.uploader, record.inGroup ? "" : record.site,
                           record.inGroup ? "" : record.dateText]
                          .filter(part => part.length > 0).join("  ·  ")
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: record.missing ? Theme.warning : Theme.textMuted
                    elide: Text.ElideRight
                    leftPadding: !record.missing && record.facts.length > 0 ? Theme.spaceXs : 0
                }
            }
        }
        AppButton {
            visible: !record.missing
            kind: "ghost"
            compact: true
            iconName: "folderOpen"
            toolTipText: "Show in folder"
            onClicked: appController.revealFile(record.path)
        }
        AppButton {
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: record.menuRequested(record.historyId, record.url, record.missing, record.kind, record.title)
        }
    }
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (record.ListView.view) record.ListView.view.currentIndex = record.index
            if (mouse.button === Qt.RightButton)
                record.menuRequested(record.historyId, record.url, record.missing, record.kind, record.title)
            else if (mouse.modifiers & Qt.ControlModifier) record.selectToggled(record.historyId, record.index)
            else if (mouse.modifiers & Qt.ShiftModifier) record.rangeRequested(record.index)
        }
        onDoubleClicked: if (!record.missing) record.playRequested(record.path, record.groupKey)
    }
}
