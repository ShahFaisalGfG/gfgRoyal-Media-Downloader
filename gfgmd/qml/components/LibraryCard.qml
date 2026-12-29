// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "MediaKind.js" as MediaKind

// One file, playlist group, or vault folder as a card in a grid: its cover over its title and a line of
// facts, with More beside them. It does what the list's rows do (LibraryFileItem, LibraryGroupItem).
Item {
    id: card

    signal activated(int index)
    signal playRequested(int index)
    signal downloadAgainRequested(int index)
    signal menuRequested(int index)
    signal selectToggled(int index)
    signal rowClicked(int index, int modifiers)

    required property int index
    required property string rowType
    required property string title
    required property string kind
    required property string thumbnail
    required property string durationText
    required property string sizeText
    required property string format
    required property string countText
    required property int fileCount
    required property bool expanded
    required property int number
    required property bool inGroup
    // In the Trash: its file is gone, so Download again takes the place of playing it.
    property bool trashed: false
    property bool current: false
    property bool selected: false
    property bool selecting: false
    readonly property bool _group: card.rowType === "group"
    readonly property bool _focused: card.current && !!card.GridView.view && card.GridView.view.activeFocus

    Accessible.role: Accessible.ListItem
    Accessible.name: (card.inGroup ? card.number + ", " : "") + card.title + ", "
        + (card._group ? card.countText + (card.expanded ? ", open" : ", closed") : MediaKind.noun(card.kind))
    Accessible.selectable: true
    Accessible.selected: card.selected
    HoverHandler { id: hover }

    RowBackground {
        id: background
        anchors.fill: parent
        anchors.rightMargin: Theme.spaceSm
        anchors.bottomMargin: Theme.spaceSm
        hovered: hover.hovered
        focused: card._focused
        selected: card.selected
        card: true
    }
    MouseArea {
        anchors.fill: background
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (card.GridView.view) card.GridView.view.currentIndex = card.index
            if (mouse.button === Qt.RightButton) card.menuRequested(card.index)
            else card.rowClicked(card.index, mouse.modifiers)
        }
        onDoubleClicked: card.activated(card.index)
    }

    ColumnLayout {
        anchors.fill: background
        anchors.margins: Theme.spaceSm
        spacing: Theme.spaceXs

        Thumb {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(width * 9 / 16)
            // A list's stacked sheets peek out above its picture.
            Layout.topMargin: card._group ? Theme.spaceXs : 0
            source: card.thumbnail
            kind: card.kind
            duration: card.durationText
            stack: card._group
            count: card.fileCount
            badge: card.kind !== "folder" && card.kind !== "file"
            pictureWidth: 384
            playable: !card.trashed && (card.kind === "video" || card.kind === "audio")
            onPlayRequested: card.playRequested(card.index)

            SelectMark {
                checked: card.selected
                shown: card.selecting || hover.hovered || card._focused
                itemName: card.title
                onToggled: card.selectToggled(card.index)
            }
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: (card.inGroup ? card.number + ". " : "") + card.title
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            font.weight: card.inGroup ? Font.Normal : Font.DemiBold
            color: Theme.text
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            ToolTip.visible: titleHover.hovered && truncated
            ToolTip.text: card.title
            ToolTip.delay: 700
            HoverHandler { id: titleHover }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 0
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: card._group ? card.countText : [card.format, card.sizeText].filter(part => part.length > 0).join(Theme.dot)
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                elide: Text.ElideRight
            }
            AppButton {
                Accessible.description: card.title
                visible: card.trashed
                kind: "ghost"
                compact: true
                iconName: "download"
                toolTipText: "Download again"
                onClicked: card.downloadAgainRequested(card.index)
            }
            AppButton {
                Accessible.description: card.title
                visible: card._group
                kind: "ghost"
                compact: true
                iconName: card.expanded ? "chevronDown" : "chevronRight"
                toolTipText: card.expanded ? "Hide files" : "Show files"
                onClicked: card.activated(card.index)
            }
            AppButton {
                Accessible.description: card.title
                kind: "ghost"
                compact: true
                iconName: "more"
                toolTipText: "More actions"
                onClicked: card.menuRequested(card.index)
            }
        }
    }
}
