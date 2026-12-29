// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The Browser page's history: the pages opened in Normal, by day, with a search. A click or Enter opens one, and
// Delete or its button takes it out. Several can be picked, to open them in tabs of their own or in a new group, or to
// take them out. Clear history asks here, as a dialog would lie under the page.
Rectangle {
    id: panel

    property bool _asking: false

    signal chosen(string address)
    // Pages picked to open in tabs of their own, or together in a new group.
    signal severalChosen(var pages, bool together)
    signal closed()

    radius: Theme.radiusLarge
    color: Theme.surface
    border.width: 1
    border.color: Theme.border
    Accessible.role: Accessible.Pane
    Accessible.name: "History"

    function _open(row) {
        var address = historyController.pages.get(row).address
        if (address) panel.chosen(address)
    }
    function _forget(row) {
        var address = historyController.pages.get(row).address
        if (address) panel._takeOut(picked.count > 0 ? picked.ids : [address])
    }
    function _takeOut(addresses) {
        historyController.forget(addresses)
        picked.anchor = -1  // the rows below have moved up
        picked.keep(panel._rows(0, list.count - 1).map(page => page.address))
    }
    function _rows(from, to) {
        var pages = []
        for (var row = from; row <= to; ++row) pages.push(historyController.pages.get(row))
        return pages
    }
    function _find(words) {
        picked.clear()
        historyController.find(words)
    }
    // Shift takes every page from the last one picked to this one.
    function _pick(row, address, modifiers) {
        if (modifiers & Qt.ShiftModifier && picked.anchor >= 0)
            picked.addRange(panel._rows(Math.min(row, picked.anchor), Math.max(row, picked.anchor)).map(page => page.address))
        else
            picked.toggle(address, row)
    }
    function _openPicked(together) {
        panel.severalChosen(panel._rows(0, list.count - 1).filter(page => picked.contains(page.address)), together)
    }

    onVisibleChanged: {
        if (!visible) return
        panel._asking = false
        search.text = ""
        panel._find("")
        search.input.forceActiveFocus()
    }

    Shortcut {
        sequence: "Escape"
        enabled: panel.visible
        onActivated: if (panel._asking) panel._asking = false
                     else if (picked.count > 0) picked.clear()
                     else panel.closed()
    }
    Timer { id: searchTimer; interval: 150; onTriggered: panel._find(search.text) }
    ListSelection { id: picked }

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
                text: "History"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
                color: Theme.text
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
        StyledTextField {
            id: search
            Layout.fillWidth: true
            pill: true
            leadingIcon: "search"
            placeholderText: "Search history"
            accessibleName: "Search history"
            onAccepted: panel._open(Math.max(0, list.currentIndex))
            Connections {
                target: search.input
                function onTextEdited() { searchTimer.restart() }
            }
            input.Keys.onDownPressed: list.forceActiveFocus()
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: historyController.pages
            clip: true
            spacing: 2
            reuseItems: true
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: true
            highlightMoveDuration: 0
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Pages opened before"
            Keys.onReturnPressed: panel._open(list.currentIndex)
            Keys.onEnterPressed: panel._open(list.currentIndex)
            Keys.onDeletePressed: panel._forget(list.currentIndex)
            Keys.onSpacePressed: panel._pick(list.currentIndex, historyController.pages.get(list.currentIndex).address, 0)

            section.property: "day"
            section.delegate: Text {
                required property string section
                textFormat: Text.PlainText
                topPadding: Theme.spaceSm
                bottomPadding: Theme.spaceXs
                leftPadding: Theme.spaceSm
                text: section
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontCaption
                font.weight: Font.DemiBold
                color: Theme.textMuted
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }

            delegate: Item {
                id: row
                required property int index
                required property string address
                required property string title
                required property string time

                width: ListView.view.width - Theme.scrollLane
                implicitHeight: texts.implicitHeight + 2 * Theme.spaceSm
                Accessible.role: Accessible.ListItem
                Accessible.name: row.title + ", " + row.address + ", " + row.time

                HoverHandler { id: hover }
                readonly property bool _picked: picked.contains(row.address)
                Accessible.selected: row._picked
                TapHandler {
                    onTapped: function (eventPoint, button) {
                        list.currentIndex = row.index
                        if (picked.count > 0 || point.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))
                            panel._pick(row.index, row.address, point.modifiers)
                        else
                            panel.chosen(row.address)
                    }
                }
                RowBackground {
                    anchors.fill: parent
                    hovered: hover.hovered
                    selected: row._picked
                    focused: row.ListView.isCurrentItem && row.ListView.view.activeFocus
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceSm
                    anchors.rightMargin: Theme.spaceXs
                    spacing: Theme.spaceSm
                    Item {
                        implicitWidth: 26
                        implicitHeight: 26
                        Image {
                            id: site
                            anchors.centerIn: parent
                            width: Theme.iconMd
                            height: Theme.iconMd
                            visible: !mark.visible && site.status === Image.Ready
                            source: speedDialController.iconFor(row.address, speedDialController.revision)
                            sourceSize: Qt.size(48, 48)
                            asynchronous: true
                            fillMode: Image.PreserveAspectFit
                            Accessible.ignored: true
                        }
                        Icon {
                            anchors.centerIn: parent
                            visible: !mark.visible && !site.visible
                            name: "globe"
                            size: Theme.iconMd
                            color: Theme.textMuted
                        }
                        SelectMark {
                            id: mark
                            plain: true
                            checked: row._picked
                            shown: hover.hovered || picked.count > 0 || row.ListView.isCurrentItem && row.ListView.view.activeFocus
                            itemName: row.title
                            onToggled: panel._pick(row.index, row.address, 0)
                        }
                    }
                    ColumnLayout {
                        id: texts
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: row.title
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                            color: Theme.text
                            elide: Text.ElideRight
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: row.address
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                            elide: Text.ElideMiddle
                        }
                    }
                    Text {
                        textFormat: Text.PlainText
                        text: row.time
                        font.family: Theme.fontFamilySmall
                        font.pixelSize: Theme.fontCaption
                        color: Theme.textMuted
                    }
                    AppButton {
                        kind: "ghost"
                        compact: true
                        iconName: "close"
                        visible: picked.count === 0
                        toolTipText: "Remove from history"
                        activeFocusOnTab: false
                        onClicked: panel._takeOut([row.address])
                    }
                }
            }

            EmptyState {
                anchors.centerIn: parent
                width: parent.width
                visible: list.count === 0
                iconName: "history"
                title: search.text.length > 0 ? "No pages match" : "No history yet"
                text: search.text.length > 0 ? "Try other words." : "Pages you open appear here."
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: picked.count > 0
            spacing: Theme.spaceXs
            AppButton {
                kind: "ghost"
                compact: true
                iconName: "delete"
                toolTipText: "Remove from history (Delete)"
                onClicked: panel._takeOut(picked.ids)
            }
            Item { Layout.fillWidth: true }
            AppButton {
                visible: picked.count > 1
                compact: true
                text: "Open as group"
                onClicked: panel._openPicked(true)
            }
            AppButton {
                kind: "primary"
                compact: true
                text: picked.count > 1 ? "Open " + picked.count : "Open"
                onClicked: panel._openPicked(false)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: picked.count === 0
            spacing: Theme.spaceSm
            AppButton {
                visible: !panel._asking
                kind: "ghost"
                compact: true
                text: "Clear history"
                iconName: "delete"
                enabled: list.count > 0
                onClicked: { panel._asking = true; clear.forceActiveFocus() }
            }
            Text {
                visible: panel._asking
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: "Clear all history?"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.text
                elide: Text.ElideRight
            }
            AppButton {
                id: clear
                visible: panel._asking
                kind: "danger"
                compact: true
                text: "Clear"
                onClicked: { historyController.clear(); search.text = ""; panel._asking = false }
            }
            AppButton { visible: panel._asking; compact: true; text: "Cancel"; onClicked: panel._asking = false }
        }
    }
}
