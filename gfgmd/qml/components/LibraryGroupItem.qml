// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "MediaKind.js" as MediaKind

// A playlist's, channel's, or post's files in the Library, as one row: its newest cover, its name,
// and how many songs, videos, and pictures. They all play in order (View all for pictures) on Enter,
// its thumbnail's Play, or its menu. Its button opens it into its files, listed under it in order,
// and Open folder shows them in File Explorer, as a file's Show in folder does; picking it picks
// all of them. In the Trash its files are gone, so Download again takes the place of playing and Open folder.
Rectangle {
    id: group

    signal expandToggled(string groupKey, bool expanded)
    signal playAllRequested(string groupKey)
    signal downloadAgainRequested(string groupKey)
    signal menuRequested(string groupKey, string title, string kind, string folder)
    signal selectToggled(string groupKey, int index)
    signal rowClicked(int index, int modifiers)

    required property int index
    required property string groupKey
    required property string title
    required property string site
    required property string kind
    required property string path
    required property string thumbnail
    required property string dateText
    required property string countText
    required property int fileCount
    required property bool expanded
    property bool trashed: false
    property bool current: false
    property bool selected: false
    property bool selecting: false
    // The keyboard's current row in a list that has focus.
    readonly property bool _focused: group.current && !!group.ListView.view && group.ListView.view.activeFocus

    implicitHeight: Math.max(Theme.rowLibrary, texts.implicitHeight + 2 * Theme.spaceSm)
    color: "transparent"
    Accessible.role: Accessible.ListItem
    Accessible.name: group.title + ", " + group.countText + (group.expanded ? ", open" : ", closed")
    Accessible.selectable: true
    Accessible.selected: group.selected
    HoverHandler { id: hover }

    RowBackground {
        anchors.fill: parent
        z: -2
        hovered: hover.hovered
        focused: group._focused
        selected: group.selected
        card: true
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        Thumb {
            Layout.preferredWidth: Theme.thumbLargeWidth
            Layout.preferredHeight: Theme.thumbLargeHeight
            source: group.thumbnail
            kind: group.kind
            stack: true
            count: group.fileCount
            // Plays them all in order, as Enter and the menu's Play all do.
            playable: !group.trashed && group.kind !== "photo"
            onPlayRequested: group.playAllRequested(group.groupKey)

            SelectMark {
                checked: group.selected
                shown: group.selecting || hover.hovered || group._focused
                itemName: group.title
                onToggled: group.selectToggled(group.groupKey, group.index)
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
                text: group.title
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                ToolTip.visible: titleHover.hovered && truncated
                ToolTip.text: group.title
                ToolTip.delay: 700
                HoverHandler { id: titleHover }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: [group.countText, group.site, group.dateText].filter(part => part.length > 0).join(Theme.dot)
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                elide: Text.ElideRight
            }
        }
        AppButton {
            kind: "ghost"
            compact: true
            text: MediaKind.count(group.fileCount, group.kind)
            iconName: group.expanded ? "chevronDown" : "chevronRight"
            Accessible.name: (group.expanded ? "Hide " : "Show ") + group.title
            onClicked: group.expandToggled(group.groupKey, !group.expanded)
        }
        AppButton {
            Accessible.description: group.title
            visible: group.trashed
            kind: "ghost"
            compact: true
            iconName: "download"
            toolTipText: "Download again"
            onClicked: group.downloadAgainRequested(group.groupKey)
        }
        AppButton {
            Accessible.description: group.title
            visible: !group.trashed
            kind: "ghost"
            compact: true
            iconName: "folderOpen"
            toolTipText: "Open folder"
            onClicked: appController.openPath(group.path)
        }
        AppButton {
            Accessible.description: group.title
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: group.menuRequested(group.groupKey, group.title, group.kind, group.path)
        }
    }
    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (group.ListView.view) group.ListView.view.currentIndex = group.index
            if (mouse.button === Qt.RightButton) group.menuRequested(group.groupKey, group.title, group.kind, group.path)
            else group.rowClicked(group.index, mouse.modifiers)
        }
        onDoubleClicked: group.expandToggled(group.groupKey, !group.expanded)
    }
}
