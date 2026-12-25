// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The videos found on the Browser page's page, when it isn't clear which one is meant: each with its
// quality, length, and file, and a mark on the one playing. A click or Enter opens its Download options.
Rectangle {
    id: panel

    signal chosen(int place)
    signal linkRequested()
    signal closed()

    radius: Theme.radiusLarge
    color: Theme.surface
    border.width: 1
    border.color: Theme.border
    Accessible.role: Accessible.Pane
    Accessible.name: "Videos on this page"

    onVisibleChanged: if (visible) list.forceActiveFocus()

    Shortcut {
        sequence: "Escape"
        enabled: panel.visible
        onActivated: panel.closed()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceLg
        spacing: Theme.spaceMd

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: list.count + " videos on this page"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
                color: Theme.text
                elide: Text.ElideRight
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            AppButton {
                kind: "ghost"
                compact: true
                iconName: "close"
                toolTipText: "Close (Esc)"
                onClicked: panel.closed()
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: browserController.videos
            clip: true
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: true
            currentIndex: 0
            highlightMoveDuration: 0
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Videos on this page"
            Keys.onReturnPressed: panel.chosen(list.currentIndex)
            Keys.onEnterPressed: panel.chosen(list.currentIndex)

            delegate: Item {
                id: row
                required property int index
                required property string quality
                required property string detail
                required property bool playing

                width: ListView.view.width - Theme.scrollLane
                implicitHeight: texts.implicitHeight + 2 * Theme.spaceSm
                Accessible.role: Accessible.ListItem
                Accessible.name: row.quality + (row.playing ? ", playing, " : ", ") + row.detail

                HoverHandler { id: hover }
                TapHandler { onTapped: panel.chosen(row.index) }
                RowBackground {
                    anchors.fill: parent
                    hovered: hover.hovered
                    focused: row.ListView.isCurrentItem && row.ListView.view.activeFocus
                    selected: false
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceSm
                    anchors.rightMargin: Theme.spaceSm
                    spacing: Theme.spaceSm
                    Icon { name: "video"; size: Theme.iconLg; color: Theme.accent }
                    ColumnLayout {
                        id: texts
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: row.quality
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                            color: Theme.text
                            elide: Text.ElideRight
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: row.detail
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                            elide: Text.ElideMiddle
                        }
                    }
                    StatusBadge { visible: row.playing; text: "Playing"; iconName: "play"; tone: "accent" }
                }
            }
        }

        AppButton {
            kind: "ghost"
            compact: true
            text: "Use the page's link"
            iconName: "link"
            onClicked: panel.linkRequested()
        }
    }
}
